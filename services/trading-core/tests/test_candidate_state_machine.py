"""候选策略安全状态机测试：审批/验证/激活分离、非法跳转、幂等、并发。"""
import pytest

from ashare_agent.strategy.manager import StrategyVersionManager


def _new_manager():
    m = StrategyVersionManager("data/test_csm.json")
    m.init_price_action_v0_1()
    return m


def test_approve_does_not_switch_active():
    m = _new_manager()
    active_before = m.get_active_strategy().version_id
    cand = m.create_candidate("候选", "desc", {})
    m.approve_version(cand.version_id)  # 第一次批准
    assert m.get_active_strategy().version_id == active_before
    assert cand.lifecycle_status == "USER_APPROVED_PENDING_VALIDATION"


def test_illegal_transition_rejected():
    m = _new_manager()
    cand = m.create_candidate("候选", "desc", {})
    # 未批准就激活 → 非法跳转
    with pytest.raises(ValueError):
        m.activate_for_training(cand.version_id)


def test_validation_failed_cannot_activate():
    m = _new_manager()
    cand = m.create_candidate("候选", "desc", {})
    m.approve_version(cand.version_id)
    m.start_validation(cand.version_id)
    m.complete_validation(cand.version_id, False)  # 验证失败
    assert cand.lifecycle_status == "VALIDATION_FAILED"
    with pytest.raises(ValueError):
        m.activate_for_training(cand.version_id)


def test_second_activation_switches_active():
    m = _new_manager()
    active_before = m.get_active_strategy().version_id
    cand = m.create_candidate("候选", "desc", {})
    m.approve_version(cand.version_id)
    m.start_validation(cand.version_id)
    m.complete_validation(cand.version_id, True)
    m.mark_ready_for_activation(cand.version_id)
    # 未标记激活前 active 不变
    assert m.get_active_strategy().version_id == active_before
    m.activate_for_training(cand.version_id)
    assert m.get_active_strategy().version_id == cand.version_id
    assert cand.lifecycle_status == "ACTIVE_FOR_TRAINING"


def test_repeated_approve_idempotent():
    m = _new_manager()
    cand = m.create_candidate("候选", "desc", {})
    m.approve_version(cand.version_id)
    # 重复批准：状态已是 USER_APPROVED_PENDING_VALIDATION，再批准应报错（幂等，不产生两个 active）
    with pytest.raises(ValueError):
        m.approve_version(cand.version_id)


def test_only_one_active_after_activation():
    m = _new_manager()
    cand1 = m.create_candidate("候选1", "desc", {})
    cand2 = m.create_candidate("候选2", "desc", {})
    # 激活 cand1
    m.approve_version(cand1.version_id)
    m.start_validation(cand1.version_id)
    m.complete_validation(cand1.version_id, True)
    m.mark_ready_for_activation(cand1.version_id)
    m.activate_for_training(cand1.version_id)
    # 只有一个 active
    active_count = sum(1 for v in m.list_versions() if v.is_active)
    assert active_count == 1
    assert m.get_active_strategy().version_id == cand1.version_id


def test_reject_preserves_history():
    m = _new_manager()
    cand = m.create_candidate("候选", "desc", {})
    m.reject_version(cand.version_id, "用户拒绝")
    assert cand.lifecycle_status == "REJECTED"
    # 历史仍在
    assert any(v.version_id == cand.version_id for v in m.list_versions())
