"""Comprehensive test suite verifying A-share trading rules, indicators, risk gate, replay, and agent flows."""
import pytest
from ashare_agent.schemas.models import (
    Account, ActionType, BarData, OrderStatus, OrderType, Position, TradeIntent
)
from ashare_agent.datafeeds.provider import MockDataProvider, LocalSqliteStore
from ashare_agent.replay.indicators import IndicatorCalculator
from ashare_agent.replay.engine import ReplayEngine
from ashare_agent.risk.gate import DeterministicRiskGate
from ashare_agent.brokers.broker import PaperBrokerAdapter
from ashare_agent.agents.llm import MockLLMProvider
from ashare_agent.agents.flow import TechnicalAnalystAgent, TraderAgent
from ashare_agent.strategy.manager import StrategyVersionManager


@pytest.fixture
def mock_store():
    store = LocalSqliteStore("data/test_market.db")
    provider = MockDataProvider()
    insts = provider.list_instruments()
    store.save_instruments(insts)
    bars = provider.download_bars("600519.SH", "2020-01-01", "2022-12-31")
    store.save_bars(bars)
    return store


def test_indicator_no_future_leakage(mock_store):
    bars = mock_store.load_bars("600519.SH")
    assert len(bars) > 100

    # Calculate indicators at index 50
    m_bar_50 = IndicatorCalculator.calculate_masked_bar(bars, 50, 0)

    # Mutate future bar (index 51)
    bars[51].close = bars[51].close * 2.0

    # Re-calculate indicators at index 50 and verify strict invariance
    m_bar_50_after = IndicatorCalculator.calculate_masked_bar(bars, 50, 0)
    assert m_bar_50.close == m_bar_50_after.close
    assert m_bar_50.ma5 == m_bar_50_after.ma5
    assert m_bar_50.ma20 == m_bar_50_after.ma20


def test_t_plus_1_and_lot_size_rule():
    risk_gate = DeterministicRiskGate()
    broker = PaperBrokerAdapter(initial_cash=100000.0, risk_gate=risk_gate)

    bar1 = BarData(
        symbol="600519.SH", dt="2023-01-03", open=100.0, high=105.0, low=98.0, close=102.0, volume=10000, amount=1000000
    )
    bar2 = BarData(
        symbol="600519.SH", dt="2023-01-04", open=103.0, high=106.0, low=101.0, close=104.0, volume=10000, amount=1000000
    )

    # 1. Buy 200 shares on Day 1（限价 103.0，下一根开盘 103.0 触及）
    intent_buy = TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=103.0, reason=["测试买入"], method_rule_ids=["EN01"])
    order, risk_res = broker.submit_intent(intent_buy, current_bar=bar1, next_bar=bar2, step_index=1)

    assert risk_res.passed is True
    assert order is not None
    assert order.status == OrderStatus.FILLED
    assert order.volume % 100 == 0  # 100 shares lot size

    # Check T+1 constraint: available volume should be 0 on the same day
    pos = broker.get_positions()["600519.SH"]
    assert pos.total_volume > 0
    assert pos.available_volume == 0

    # 2. Attempt to sell on the same day -> MUST be rejected by T+1
    intent_sell = TradeIntent(action=ActionType.SELL, position_pct=1.0, limit_price=100.0, reason=["测试卖出"], method_rule_ids=["EX01"])
    _, risk_sell_res = broker.submit_intent(intent_sell, current_bar=bar1, next_bar=bar2, step_index=1)
    assert risk_sell_res.passed is False
    assert "RK03" in risk_sell_res.rule_ids  # T+1 intercept

    # Settle to next day (T+1 unlock)
    broker.settle_t_plus_1()
    assert pos.available_volume == pos.total_volume

    # Now sell on Day 2 -> should pass
    _, risk_sell_day2 = broker.submit_intent(intent_sell, current_bar=bar2, next_bar=bar2, step_index=2)
    assert risk_sell_day2.passed is True


def test_limit_up_down_liquidity_rejection():
    risk_gate = DeterministicRiskGate()
    broker = PaperBrokerAdapter(initial_cash=100000.0, risk_gate=risk_gate)

    limit_up_bar = BarData(
        symbol="600519.SH", dt="2023-01-05", open=110.0, high=110.0, low=110.0, close=110.0, volume=1000, amount=110000
    )
    # Buy on limit up -> rejected due to liquidity match rule
    intent_buy = TradeIntent(action=ActionType.BUY, position_pct=0.3, limit_price=110.0, reason=["测试"], method_rule_ids=["EN01"])
    _, risk_res = broker.submit_intent(intent_buy, current_bar=limit_up_bar, next_bar=limit_up_bar, step_index=1)
    assert risk_res.passed is False
    assert "RK04" in risk_res.rule_ids


def test_emergency_stop():
    risk_gate = DeterministicRiskGate()
    broker = PaperBrokerAdapter(initial_cash=100000.0, risk_gate=risk_gate)
    bar = BarData(
        symbol="600519.SH", dt="2023-01-06", open=50.0, high=52.0, low=49.0, close=51.0, volume=10000, amount=500000
    )

    risk_gate.trigger_emergency_stop()
    intent = TradeIntent(action=ActionType.BUY, position_pct=0.2, limit_price=50.0, reason=["测试"], method_rule_ids=["EN01"])
    _, res = broker.submit_intent(intent, current_bar=bar, next_bar=bar, step_index=1)
    assert res.passed is False
    assert "RK00" in res.rule_ids

    risk_gate.release_emergency_stop()
    _, res2 = broker.submit_intent(intent, current_bar=bar, next_bar=bar, step_index=1)
    assert res2.passed is True


@pytest.mark.asyncio
async def test_agent_flow():
    llm = MockLLMProvider()
    tech = TechnicalAnalystAgent(llm)
    trader = TraderAgent(llm)

    visible_bars = [
        IndicatorCalculator.calculate_masked_bar([
            BarData(symbol="MASKED", dt=f"2023-01-{i:02d}", open=10.0+i*0.1, high=10.5+i*0.1, low=9.8+i*0.1, close=10.2+i*0.1, volume=50000, amount=500000)
            for i in range(1, 20)
        ], idx, idx)
        for idx in range(19)
    ]

    tech_res = await tech.analyze(visible_bars)
    assert "trend" in tech_res

    intent, _ = await trader.decide(visible_bars, tech_res, Position(symbol="MASKED"), {})
    assert intent.action in (ActionType.BUY, ActionType.SELL, ActionType.HOLD, ActionType.WAIT)
    assert intent.confidence >= 0


def test_strategy_version_isolation():
    manager = StrategyVersionManager("data/test_strat.json")
    active = manager.get_active_strategy()
    assert active.is_active is True

    cand = manager.create_candidate("TestCandidate", "Desc", {})
    assert cand.is_active is False
    assert cand.status == "CANDIDATE"

    # Validate candidate without overwriting active
    bars = MockDataProvider(seed=1).download_bars("600519.SH", "2020-01-01", "2021-01-01")
    report = manager.validate_candidate(cand.version_id, bars)
    assert report.executable is False  # 空规则 → 不可执行，需人工标注
    assert manager.get_active_strategy().version_id == active.version_id

    # 第一次批准不切 active
    manager.approve_version(cand.version_id)
    assert manager.get_active_strategy().version_id == active.version_id
    # 验证通过 → 标记可激活 → 第二次明确激活
    manager.start_validation(cand.version_id)
    manager.complete_validation(cand.version_id, True)
    manager.mark_ready_for_activation(cand.version_id)
    manager.activate_for_training(cand.version_id)
    assert manager.get_active_strategy().version_id == cand.version_id
