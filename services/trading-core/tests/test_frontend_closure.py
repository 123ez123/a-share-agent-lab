"""前端产品闭环后端测试：画线持久化、对比聚合、参数候选版本、active隔离。"""
import pytest

from ashare_agent.storage.repository import TrainingRepository
from ashare_agent.strategy.manager import StrategyVersionManager


def test_drawing_persistence_and_visible_time(tmp_path):
    repo = TrainingRepository(str(tmp_path / "training.db"))
    repo.save_drawing({
        "episode_id": "ep_1", "symbol": "MASKED", "visible_bar_time": "2023-06-15",
        "drawing_type": "SUPPORT", "price_lower": 18.0, "price_upper": 18.5,
    })
    drawings = repo.list_drawings("ep_1")
    assert len(drawings) == 1
    d = drawings[0]
    assert d["drawing_type"] == "SUPPORT"
    assert d["price_lower"] == 18.0
    assert d["price_upper"] == 18.5
    assert d["visible_bar_time"] == "2023-06-15"


def test_drawing_delete_and_clear(tmp_path):
    repo = TrainingRepository(str(tmp_path / "training.db"))
    repo.save_drawing({"episode_id": "ep_1", "symbol": "M", "visible_bar_time": "2023-06-15", "drawing_type": "SUPPORT", "price_lower": 18.0, "price_upper": 18.5})
    d = repo.list_drawings("ep_1")[0]
    repo.delete_drawing(d["drawing_id"])
    assert repo.list_drawings("ep_1") == []
    # clear
    repo.save_drawing({"episode_id": "ep_1", "symbol": "M", "visible_bar_time": "2023-06-15", "drawing_type": "RESISTANCE", "price_lower": 20.0, "price_upper": 20.5})
    repo.clear_drawings("ep_1")
    assert repo.list_drawings("ep_1") == []


def test_comparison_aggregation_deterministic(tmp_path):
    """对比聚合确定性：一致率非准确率。"""
    repo = TrainingRepository(str(tmp_path / "compare.db"))
    repo.create_episode({"episode_id": "ep_c", "status": "ACTIVE", "initial_cash": 100000, "created_at": "2023-01-01T00:00:00"})
    repo.save_decision({"episode_id": "ep_c", "bar_time": "2023-06-15", "actor": "human", "action": "BUY", "details": {"setup": "BULLISH_PINBAR"}})
    repo.save_decision({"episode_id": "ep_c", "bar_time": "2023-06-15", "actor": "agent", "action": "BUY", "details": {"setup": "BULLISH_PINBAR"}})
    repo.save_decision({"episode_id": "ep_c", "bar_time": "2023-06-16", "actor": "human", "action": "SELL", "details": {"setup": "BREAKOUT"}})
    repo.save_decision({"episode_id": "ep_c", "bar_time": "2023-06-16", "actor": "agent", "action": "HOLD", "details": {"setup": "NONE"}})

    decisions = repo.list_decisions("ep_c")
    human = [d for d in decisions if d["actor"] == "human"]
    agent_by_bar = {d["bar_time"]: d for d in decisions if d["actor"] == "agent"}
    # 配对比较
    action_agree = 0
    setup_agree = 0
    compared = 0
    for h in human:
        a = agent_by_bar.get(h["bar_time"])
        if a is None:
            continue
        compared += 1
        if h["action"] == a["action"]:
            action_agree += 1
        if (h["details"].get("setup") or None) == (a["details"].get("setup") or None):
            setup_agree += 1
    assert compared == 2
    assert action_agree == 1  # 第一个 BUY=BUY 一致，第二个 SELL≠HOLD 不一致
    assert setup_agree == 1  # 第一个一致，第二个不一致


def test_parameter_candidate_not_auto_activate():
    m = StrategyVersionManager("data/test_param_cand.json")
    m.init_price_action_v0_1()
    active_before = m.get_active_strategy()
    cand = m.create_candidate("参数候选", "用户修改参数", {**active_before.rules, "PARAMS": {"stop_buffer_pct": 0.008}})
    assert cand.is_active is False
    assert m.get_active_strategy().version_id == active_before.version_id


def test_active_isolation_after_approve():
    m = StrategyVersionManager("data/test_active_iso.json")
    m.init_price_action_v0_1()
    active_before = m.get_active_strategy().version_id
    cand = m.create_candidate("候选", "desc", {})
    # 第一次批准后 active 仍不变（只进入待验证）
    m.approve_version(cand.version_id)
    assert m.get_active_strategy().version_id == active_before
    assert cand.lifecycle_status == "USER_APPROVED_PENDING_VALIDATION" or cand.lifecycle_status in ("USER_APPROVED_PENDING_VALIDATION",)
    # 验证通过 + 第二次激活后才切换
    m.start_validation(cand.version_id)
    m.complete_validation(cand.version_id, True)
    m.mark_ready_for_activation(cand.version_id)
    m.activate_for_training(cand.version_id)
    assert m.get_active_strategy().version_id == cand.version_id
