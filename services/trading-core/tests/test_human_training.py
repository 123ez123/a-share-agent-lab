"""用户盲测训练闭环测试：决策持久化、未来隔离、Agent对比、候选版本门。"""
import pytest

from ashare_agent.storage.repository import TrainingRepository
from ashare_agent.strategy.manager import StrategyVersionManager


def test_user_decision_persists_details(tmp_path):
    repo = TrainingRepository(str(tmp_path / "training.db"))
    repo.create_episode({
        "episode_id": "ep_1", "status": "ACTIVE", "initial_cash": 100000,
        "created_at": "2023-01-01T00:00:00",
    })
    repo.save_decision({
        "episode_id": "ep_1", "actor": "human", "action": "BUY",
        "reasons": ["支撑区看涨Pinbar"], "rule_ids": ["MANUAL"],
        "details": {
            "setup": "BULLISH_PINBAR",
            "support_zone": {"lower": 18.0, "upper": 18.5},
            "invalidation_price": 17.8,
            "entry_price": 19.0,
            "stop_price": 17.75,
            "target_price": 22.0,
            "visible_last_bar": "2023-06-15",
            "drawings": [{"type": "SUPPORT", "price": 18.2}],
        },
    })
    decisions = repo.list_decisions("ep_1")
    assert len(decisions) == 1
    d = decisions[0]
    assert d["details"]["setup"] == "BULLISH_PINBAR"
    assert d["details"]["support_zone"]["lower"] == 18.0
    assert d["details"]["visible_last_bar"] == "2023-06-15"
    assert len(d["details"]["drawings"]) == 1


def test_decision_visible_last_bar_recorded():
    """决策记录用户提交时实际可见的最后一根K线，禁止未来信息。"""
    repo = TrainingRepository("data/test_human.db")
    repo.create_episode({"episode_id": "ep_2", "status": "ACTIVE", "initial_cash": 100000, "created_at": "2023-01-01T00:00:00"})
    repo.save_decision({
        "episode_id": "ep_2", "actor": "human", "action": "WATCH",
        "reasons": ["观望"], "details": {"visible_last_bar": "2023-01-15"},
    })
    d = repo.list_decisions("ep_2")[0]
    assert d["details"]["visible_last_bar"] == "2023-01-15"


def test_candidate_not_auto_activated():
    """候选版本不能自动激活，必须用户批准。"""
    m = StrategyVersionManager("data/test_pa_cand.json")
    m.init_price_action_v0_1()
    active_before = m.get_active_strategy().version_id
    cand = m.create_candidate("测试候选", "desc", {})
    assert cand.is_active is False
    assert m.get_active_strategy().version_id == active_before


def test_parameter_change_creates_new_version():
    """参数修改生成新候选版本，不原地覆盖 active。"""
    m = StrategyVersionManager("data/test_pa_param.json")
    m.init_price_action_v0_1()
    active_before = m.get_active_strategy()
    # 修改参数 → 创建候选
    cand = m.create_candidate("参数修改", "修改stop_buffer", active_before.rules)
    assert cand.version_id != active_before.version_id
    assert active_before.is_active is True
    assert cand.is_active is False


def test_review_does_not_overwrite_original_decision():
    """复盘不覆盖原始决策记录。"""
    repo = TrainingRepository("data/test_human_review.db")
    repo.create_episode({"episode_id": "ep_3", "status": "ACTIVE", "initial_cash": 100000, "created_at": "2023-01-01T00:00:00"})
    repo.save_decision({
        "decision_id": "dec_orig", "episode_id": "ep_3", "actor": "human",
        "action": "BUY", "reasons": ["原始判断"], "details": {"setup": "BREAKOUT"},
    })
    # 复盘保存（独立表）
    repo.save_review({
        "review_id": "rev_1", "episode_id": "ep_3", "summary": "复盘",
        "error_categories": ["CHASED_GAP"], "candidate_changes": [],
    })
    # 原始决策仍在
    d = repo.list_decisions("ep_3")[0]
    assert d["details"]["setup"] == "BREAKOUT"
    assert d["reasons"] == ["原始判断"]
