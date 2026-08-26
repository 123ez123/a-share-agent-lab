"""缺陷修复回归测试：数据隔离、持久化、Schema 校验、撮合、风控、LLM 工厂、回测。

所有测试使用独立临时数据库，绝不污染正式数据库。
"""
import pytest
from pydantic import ValidationError

from ashare_agent.schemas.models import (
    ActionType, BarData, DataSource, OrderStatus, OrderType, Position, TradeIntent
)
from ashare_agent.datafeeds.provider import (
    MockDataProvider, LocalSqliteStore, validate_bars, DataIntegrityError,
)
from ashare_agent.risk.gate import DeterministicRiskGate
from ashare_agent.brokers.broker import PaperBrokerAdapter
from ashare_agent.agents.llm import create_llm_provider, MockLLMProvider
from ashare_agent.strategy.backtest import run_backtest, extract_executable_params
from ashare_agent.strategy.manager import StrategyVersionManager
from ashare_agent.storage.repository import TrainingRepository


# ---------------------------------------------------------------------------
# 数据完整性
# ---------------------------------------------------------------------------
def test_mock_prices_bounded():
    """Mock 生成器价格必须有界、为正、有限，且 OHLC 关系正确。"""
    provider = MockDataProvider(seed=42)
    bars = provider.download_bars("300750.SZ", "2020-01-01", "2023-12-31")
    for b in bars:
        assert b.close > 0 and b.close < 1e6, f"价格越界: {b.close}"
        assert b.high >= max(b.open, b.close) - 1e-9
        assert b.low <= min(b.open, b.close) + 1e-9
        assert b.high >= b.low
        assert b.volume >= 0
        assert b.source == DataSource.MOCK


def test_validate_bars_rejects_corruption():
    good_bar = BarData(symbol="X.SH", dt="2023-01-03", open=10, high=11, low=9, close=10.5, volume=100, amount=1000, source=DataSource.BAOSTOCK)
    nan_bar = BarData(symbol="X.SH", dt="2023-01-04", open=float("nan"), high=11, low=9, close=10, volume=100, amount=1000)
    ohlc_bad = BarData(symbol="X.SH", dt="2023-01-05", open=10, high=9, low=9, close=10, volume=100, amount=1000)  # high < open
    huge_bar = BarData(symbol="X.SH", dt="2023-01-06", open=1e50, high=1e50, low=1e50, close=1e50, volume=100, amount=1000)

    good, violations = validate_bars([good_bar, nan_bar, ohlc_bad, huge_bar])
    assert len(good) == 1
    assert len(violations) == 3
    reasons = [v["reason"] for v in violations]
    assert any("NaN" in r for r in reasons)
    assert any("OHLC" in r for r in reasons)
    assert any("数量级" in r for r in reasons)


def test_mock_does_not_write_production_db(tmp_path):
    """Mock 数据写入独立 demo 库，不污染正式库。"""
    prod_db = str(tmp_path / "market.db")
    demo_db = str(tmp_path / "demo.db")
    prod = LocalSqliteStore(prod_db)
    demo = LocalSqliteStore(demo_db)
    mock = MockDataProvider(seed=1)
    bars = mock.download_bars("600519.SH", "2023-01-01", "2023-06-01")
    demo.save_bars(bars, validate=True)
    # 正式库应保持为空
    assert prod.list_saved_symbols() == []
    assert prod.corrupt_stats()["corrupt_bars"] == 0


# ---------------------------------------------------------------------------
# 持久化
# ---------------------------------------------------------------------------
def test_episode_and_decision_persistence(tmp_path):
    repo = TrainingRepository(str(tmp_path / "training.db"))
    repo.create_episode({
        "episode_id": "ep_test", "random_seed": 42, "masked_symbol": "MASKED",
        "real_symbol": "600519.SH", "status": "ACTIVE", "initial_cash": 100000,
        "created_at": "2023-01-01T00:00:00",
    })
    repo.save_decision({
        "decision_id": "dec_1", "episode_id": "ep_test", "actor": "human",
        "action": "BUY", "reasons": ["测试"], "rule_ids": ["EN01"], "risk_passed": True,
    })
    assert repo.count_episodes() == 1
    assert len(repo.list_decisions("ep_test")) == 1
    # 幂等：重复写入同一 decision_id 不产生重复
    repo.save_decision({
        "decision_id": "dec_1", "episode_id": "ep_test", "actor": "human",
        "action": "BUY", "reasons": ["测试"], "rule_ids": ["EN01"], "risk_passed": True,
    })
    assert len(repo.list_decisions("ep_test")) == 1


def test_review_persistence(tmp_path):
    repo = TrainingRepository(str(tmp_path / "training.db"))
    repo.save_review({
        "review_id": "rev_1", "episode_id": "ep_x", "summary": "测试复盘",
        "error_categories": ["追高"], "candidate_changes": [], "confidence": 0.5,
    })
    reviews = repo.list_reviews("ep_x")
    assert len(reviews) == 1
    assert reviews[0]["summary"] == "测试复盘"


# ---------------------------------------------------------------------------
# TradeIntent Schema 校验
# ---------------------------------------------------------------------------
def test_trade_intent_rejects_missing_reason():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=10.0, method_rule_ids=["EN01"])


def test_trade_intent_rejects_missing_rule_ids():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=10.0, reason=["测试"])


def test_trade_intent_rejects_position_over_100():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=1.5, limit_price=10.0, reason=["测试"], method_rule_ids=["EN01"])


def test_trade_intent_rejects_negative_position():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=-0.1, limit_price=10.0, reason=["测试"], method_rule_ids=["EN01"])


def test_trade_intent_rejects_limit_without_price():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=0.3, order_type=OrderType.LIMIT, reason=["测试"], method_rule_ids=["EN01"])


def test_trade_intent_rejects_unknown_field():
    with pytest.raises(ValidationError):
        TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=10.0, reason=["测试"], method_rule_ids=["EN01"], quantity=100)


# ---------------------------------------------------------------------------
# 撮合：限价 / 部分成交 / 滑点
# ---------------------------------------------------------------------------
def _make_bars():
    return [
        BarData(symbol="600519.SH", dt="2023-01-03", open=100, high=105, low=98, close=102, volume=10000, amount=1000000),
        BarData(symbol="600519.SH", dt="2023-01-04", open=103, high=106, low=101, close=104, volume=10000, amount=1000000),
    ]


def test_limit_order_untouched_not_filled():
    broker = PaperBrokerAdapter(risk_gate=DeterministicRiskGate())
    bar1, bar2 = _make_bars()
    # 买入限价 99，但下一根 low=101，未触及 → 不成交（挂单 ACCEPTED）
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, order_type=OrderType.LIMIT, limit_price=99.0, reason=["测试"], method_rule_ids=["EN01"])
    order, res = broker.submit_intent(intent, current_bar=bar1, next_bar=bar2, step_index=1)
    assert res.passed is True
    assert order is not None and order.status == OrderStatus.ACCEPTED
    assert order.filled_volume == 0


def test_limit_order_touched_filled():
    broker = PaperBrokerAdapter(risk_gate=DeterministicRiskGate())
    bar1, bar2 = _make_bars()
    # 买入限价 102，下一根 low=101 <= 102 触及 → 成交
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, order_type=OrderType.LIMIT, limit_price=102.0, reason=["测试"], method_rule_ids=["EN01"])
    order, res = broker.submit_intent(intent, current_bar=bar1, next_bar=bar2, step_index=1)
    assert order is not None and order.status == OrderStatus.FILLED


def test_partial_fill():
    broker = PaperBrokerAdapter(risk_gate=DeterministicRiskGate(), participation_rate=0.5)
    bar1, bar2 = _make_bars()
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, order_type=OrderType.LIMIT, limit_price=103.0, reason=["测试"], method_rule_ids=["EN01"])
    order, res = broker.submit_intent(intent, current_bar=bar1, next_bar=bar2, step_index=1)
    assert order is not None
    assert order.status in (OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED)
    assert 0 < order.filled_volume <= order.volume


def test_cancel_order():
    broker = PaperBrokerAdapter(risk_gate=DeterministicRiskGate())
    bar1, bar2 = _make_bars()
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, order_type=OrderType.LIMIT, limit_price=99.0, reason=["测试"], method_rule_ids=["EN01"])
    order, _ = broker.submit_intent(intent, current_bar=bar1, next_bar=bar2, step_index=1)
    # 未成交订单可撤
    cancelled = broker.cancel_order(order.order_id)
    assert cancelled is not None and cancelled.status == OrderStatus.CANCELLED


# ---------------------------------------------------------------------------
# 硬风控
# ---------------------------------------------------------------------------
def test_total_position_limit():
    gate = DeterministicRiskGate(max_total_position_pct=0.5)
    bar = BarData(symbol="600519.SH", dt="2023-01-03", open=100, high=105, low=98, close=102, volume=10000, amount=1000000)
    account = __import__("ashare_agent.schemas.models", fromlist=["Account"]).Account(initial_cash=100000, cash=100000, total_equity=100000)
    pos = Position(symbol="600519.SH", market_value=0)  # 当前 symbol 无持仓
    # 其他持仓已占总资产 60%，买入后总仓位将超 50% 上限
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=100.0, reason=["测试"], method_rule_ids=["EN01"])
    res = gate.validate_intent(intent, account, pos, bar, next_bar_open=100.0, total_position_market_value=60000)
    assert res.passed is False
    assert "PS02" in res.rule_ids


def test_duplicate_order_rejected():
    gate = DeterministicRiskGate()
    bar = BarData(symbol="600519.SH", dt="2023-01-03", open=100, high=105, low=98, close=102, volume=10000, amount=1000000)
    account = __import__("ashare_agent.schemas.models", fromlist=["Account"]).Account(initial_cash=100000, cash=100000, total_equity=100000)
    pos = Position(symbol="600519.SH")
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=100.0, reason=["测试"], method_rule_ids=["EN01"])
    r1 = gate.validate_intent(intent, account, pos, bar, next_bar_open=100.0, total_position_market_value=0, episode_id="ep1")
    r2 = gate.validate_intent(intent, account, pos, bar, next_bar_open=100.0, total_position_market_value=0, episode_id="ep1")
    assert r1.passed is True
    assert r2.passed is False
    assert "RK06" in r2.rule_ids


def test_order_frequency_limit():
    gate = DeterministicRiskGate(max_orders_per_bar=1)
    bar = BarData(symbol="600519.SH", dt="2023-01-03", open=100, high=105, low=98, close=102, volume=10000, amount=1000000)
    account = __import__("ashare_agent.schemas.models", fromlist=["Account"]).Account(initial_cash=100000, cash=100000, total_equity=100000)
    pos = Position(symbol="600519.SH")
    intent1 = TradeIntent(action=ActionType.BUY, position_pct=0.2, limit_price=100.0, reason=["测试"], method_rule_ids=["EN01"])
    # 不同 order_type 以区分幂等键，从而命中频率限制（而非重复订单）
    intent2 = TradeIntent(action=ActionType.BUY, position_pct=0.2, order_type=OrderType.MARKET, reason=["测试2"], method_rule_ids=["EN01"])
    r1 = gate.validate_intent(intent1, account, pos, bar, next_bar_open=100.0, total_position_market_value=0, episode_id="ep1")
    r2 = gate.validate_intent(intent2, account, pos, bar, next_bar_open=100.0, total_position_market_value=0, episode_id="ep1")
    assert r1.passed is True
    assert r2.passed is False
    assert "RK07" in r2.rule_ids


# ---------------------------------------------------------------------------
# LLM 工厂
# ---------------------------------------------------------------------------
def test_llm_factory_mock():
    p = create_llm_provider({"LLM_PROVIDER": "mock"})
    assert isinstance(p, MockLLMProvider)


def test_llm_factory_anthropic_missing_key_raises():
    from ashare_agent.agents.llm import AnthropicProvider
    p = create_llm_provider({"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "", "LLM_API_KEY": ""})
    assert isinstance(p, AnthropicProvider)
    with pytest.raises(RuntimeError):
        import asyncio
        asyncio.run(p.generate("s", "u"))


def test_llm_factory_unknown_raises():
    with pytest.raises(ValueError):
        create_llm_provider({"LLM_PROVIDER": "unknown"})


# ---------------------------------------------------------------------------
# 真实回测
# ---------------------------------------------------------------------------
def test_backtest_executable_changes_with_market():
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2022-01-01", "2023-01-01")
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r1 = run_backtest(bars, params)
    # 修改行情 → 结果应变化（真实计算，非硬编码）
    bars2 = MockDataProvider(seed=8).download_bars("600519.SH", "2022-01-01", "2023-01-01")
    r2 = run_backtest(bars2, params)
    assert r1.executable and r2.executable
    # 两个不同行情至少有一个指标不同（或交易次数不同）
    assert (r1.total_return_pct != r2.total_return_pct) or (r1.trade_count != r2.trade_count)


def test_backtest_text_only_rules_not_executable():
    rules = {"EN01": {"name": "放量突破", "condition": "纯文本描述"}}
    assert extract_executable_params(rules) is None
