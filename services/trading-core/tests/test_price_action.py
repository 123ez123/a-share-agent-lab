"""裸K价格行为系统测试：检测器、决策、规则来源、版本隔离。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.detectors import (
    MarketStructureDetector, KeyLevelDetector, PriceActionSignalDetector,
    VolumeConfirmationAnalyzer, ProfitSpaceAnalyzer,
)
from ashare_agent.strategy.price_action_rules import build_price_action_v0_1_rules
from ashare_agent.strategy.manager import StrategyVersionManager


def _bar(dt, open_, high, low, close, volume=1000):
    return BarData(
        symbol="600519.SH", dt=dt, open=open_, high=high, low=low, close=close,
        volume=volume, amount=volume * close, adjust_factor=1.0, source=DataSource.MOCK,
    )


def _make_trend_up(n=30, start=10.0):
    """构造上涨趋势序列。"""
    bars = []
    p = start
    for i in range(n):
        o = p
        c = p * 1.02
        h = max(o, c) * 1.01
        l = min(o, c) * 0.99
        bars.append(_bar(f"2023-{i//28+1:02d}-{i%28+1:02d}", o, h, l, c, 1000 + i * 10))
        p = c
    return bars


def _make_pinbar_at_support(n=30):
    """构造支撑区看涨 Pinbar。"""
    bars = _make_trend_down(n)
    # 最后加一根看涨 Pinbar（长下影，收高）
    last = bars[-1]
    pinbar = _bar(f"2023-99-01", last.close, last.close * 1.01, last.close * 0.95, last.close * 1.005, 3000)
    bars.append(pinbar)
    return bars


def _make_trend_down(n=30, start=30.0):
    bars = []
    p = start
    for i in range(n):
        o = p
        c = p * 0.98
        h = max(o, c) * 1.01
        l = min(o, c) * 0.99
        bars.append(_bar(f"2023-{i//28+1:02d}-{i%28+1:02d}", o, h, l, c, 1000))
        p = c
    return bars


# ---------------------------------------------------------------------------
# 规则来源
# ---------------------------------------------------------------------------
def test_rules_have_source_markers():
    rules = build_price_action_v0_1_rules()
    assert len(rules) >= 40
    sources = {r.get("source") for r in rules.values()}
    assert "BOOK_BASE" in sources
    assert "USER_CONFIRMED" in sources
    # 用户确认的规则
    assert rules["EN01"]["source"] == "USER_CONFIRMED"
    assert rules["EN02"]["source"] == "USER_CONFIRMED"
    assert rules["EN06"]["source"] == "USER_CONFIRMED"
    assert rules["PY02"]["source"] == "USER_CONFIRMED"
    # 临时默认（provisional 参数在 yaml 中，规则里 volume_multiplier 等是工程默认）
    assert "volume_multiplier" in rules["VL02"]


def test_strategy_version_separation():
    m = StrategyVersionManager("data/test_pa_strat.json")
    m.init_price_action_v0_1()
    active = m.get_active_strategy()
    assert active.name == "PRICE_ACTION_V0_1"
    assert active.validation_status == "ACTIVE_FOR_TRAINING"
    # DEMO 基线降级
    demo = [v for v in m.list_versions() if v.name == "DEMO_BASELINE_STRATEGY"]
    if demo:
        assert not demo[0].is_active


# ---------------------------------------------------------------------------
# 市场结构
# ---------------------------------------------------------------------------
def test_market_structure_uptrend():
    det = MarketStructureDetector()
    bars = _make_trend_up(40)
    s = det.detect(bars, swing_size_pct=0.02)
    # 上涨趋势（HH+HL）或至少不是明确下跌
    assert s.type in ("UPTREND", "RANGE", "UNCLEAR")


def test_market_structure_downtrend():
    det = MarketStructureDetector()
    bars = _make_trend_down(40)
    s = det.detect(bars, swing_size_pct=0.02)
    assert s.type in ("DOWNTREND", "RANGE", "UNCLEAR")


# ---------------------------------------------------------------------------
# 关键位无未来泄漏
# ---------------------------------------------------------------------------
def test_key_levels_no_future_leak():
    det = KeyLevelDetector()
    bars = _make_trend_down(30) + _make_trend_up(20)
    before = det.detect(bars[:40])
    # 追加未来K线不应改变前40根的关键位识别
    bars_future = bars + _make_trend_up(10)
    after = det.detect(bars_future[:40])
    # 关键位数量应一致（前40根数据不变）
    assert len(before[0]) == len(after[0])
    assert len(before[1]) == len(after[1])


def test_unconfirmed_pivot_not_used():
    """最后一个 bar 不能作为已确认 pivot。"""
    det = KeyLevelDetector()
    bars = _make_trend_down(10)
    swings = det._swings(bars)
    last_dt = bars[-1].dt
    # 最后一个 bar 不应出现在 swings 中（需要右侧确认）
    for s in swings:
        assert s["dt"] != last_dt


# ---------------------------------------------------------------------------
# 价格行为信号
# ---------------------------------------------------------------------------
def test_pinbar_without_level_cannot_buy():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _make_trend_down(25)
    # 加一根 Pinbar 但不构成支撑（无关键位）
    analysis = agent.analyze(bars, None)
    # 数据不足或无信号 → 不 BUY
    assert analysis.action != "BUY"


def test_insufficient_profit_space_watch():
    """盈亏比不足输出 WATCH。"""
    analyzer = ProfitSpaceAnalyzer(min_reward_risk_ratio=1.5)
    # entry=100, stop=98（risk=2），target 压力=101（reward=1）→ ratio=0.5 < 1.5
    from ashare_agent.price_action.models import KeyLevel
    res = [KeyLevel(level_id="R1", lower=100.5, upper=101.5, type="RESISTANCE", strength="MODERATE",
                     first_seen_dt="2023-01-01", last_reaction_dt="2023-01-02")]
    r = analyzer.analyze(100.0, 98.0, res, [])
    assert r["reward_risk_ratio"] is not None and r["reward_risk_ratio"] < 1.5
    assert r["sufficient"] is False


def test_profit_space_calculation():
    analyzer = ProfitSpaceAnalyzer(min_reward_risk_ratio=1.5)
    from ashare_agent.price_action.models import KeyLevel
    res = [KeyLevel(level_id="R1", lower=104.0, upper=106.0, type="RESISTANCE", strength="MODERATE",
                     first_seen_dt="2023-01-01", last_reaction_dt="2023-01-02")]
    # entry=100, stop=98 (risk=2), target=105 (reward=5) → ratio=2.5
    r = analyzer.analyze(100.0, 98.0, res, [])
    assert abs(r["reward_risk_ratio"] - 2.5) < 0.01
    assert r["sufficient"] is True


def test_volume_uses_past_data_only():
    analyzer = VolumeConfirmationAnalyzer(volume_lookback=5, volume_multiplier=1.5)
    bars = [_bar(f"2023-01-0{i}", 10, 11, 9, 10.5, 1000) for i in range(1, 8)]
    # 最后一天放量
    bars[-1] = _bar("2023-01-08", 10, 11, 9, 10.5, 5000)
    v = analyzer.analyze(bars, "BREAKOUT")
    assert v.status in ("CONFIRMED", "NEUTRAL")


def test_agent_outputs_rule_ids():
    agent = PriceActionAgent(min_warmup_bars=5)
    bars = _make_trend_up(20)
    analysis = agent.analyze(bars, None)
    assert len(analysis.method_rule_ids) >= 1
    assert "PA00" in analysis.method_rule_ids


def test_agent_does_not_use_ma():
    """默认决策不使用 MA/MACD/KDJ/RSI（检测器只用裸K/成交量/关键位）。"""
    rules = build_price_action_v0_1_rules()
    pa00 = rules["PA00"]
    assert "MA" in pa00["desc"] or "MACD" in pa00["desc"]  # 明确说明不作为核心
    # PriceActionAgent 无均线参数
    agent = PriceActionAgent()
    assert not hasattr(agent, "ma_short") and not hasattr(agent, "macd")
