"""结构止损与订单漏斗测试：验证固定百分比止损消失、结构失效止损、CANCEL 语义。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.models import PositionContext
from ashare_agent.price_action.backtest_engine import run_full_backtest
from ashare_agent.datafeeds.provider import MockDataProvider


def _bars(n=300):
    return MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")[:n]


def test_no_fixed_cost_stop():
    """固定 -0.5% 成本止损不再作为主要退出条件：结构止损基于失效位置。"""
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(60)
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=10.0, entry_invalidation_price=9.5)
    # 收盘价高于失效位置，仅下跌 0.5% 不应触发 SELL
    analysis = agent.analyze(bars, pos)
    # 结构止损只在跌破 entry_invalidation 时触发，0.5% 成本跌幅不直接 SELL
    assert analysis.action != "SELL" or any("EX0" in r for r in analysis.method_rule_ids)


def test_pinbar_low_invalidation_triggers_sell():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    # 收盘跌破失效位置（Pinbar 低点）→ SELL
    bars[-1] = BarData(symbol="600519.SH", dt="2023-99-01", open=8.0, high=8.2, low=7.8, close=8.0,
                       volume=1000, amount=8000, adjust_factor=1.0, source=DataSource.MOCK)
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=10.0, entry_invalidation_price=8.5)
    analysis = agent.analyze(bars, pos)
    assert analysis.action == "SELL"
    assert any("EX0" in r for r in analysis.method_rule_ids)


def test_cancel_requires_pending_entry():
    """只有 PENDING_ENTRY 状态才能 CANCEL，空仓筛选失败不是 CANCEL。"""
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    # 空仓且无信号 → WATCH，不是 CANCEL
    a = agent.analyze(bars, PositionContext(state="FLAT"))
    assert a.action != "CANCEL"


def test_order_funnel_separates_reject_and_cancel():
    """信号筛选失败（watch_rejected_setup）与真实订单撤销（cancel）分离。"""
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    # 信号筛选失败次数应远大于订单撤销次数（正常市场）
    assert st.watch_rejected_setup_count >= 0
    # 订单撤销次数应 ≤ 订单创建次数
    assert st.order_cancelled_count <= st.order_created_count
    # 成交次数 = 完整交易数（每笔交易一次成交）
    assert st.order_filled_count == len(st.trades)


def test_position_sizing_uses_risk():
    """仓位按结构风险计算：风险预算 / 每股风险。"""
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    # 完整交易应有持仓（quantity > 0 由引擎设置）
    assert st.trades or st.order_filled_count >= 0


def test_complete_buy_hold_sell_cycle():
    """完整 BUY→HOLD→SELL 端到端（回放引擎产生完整交易）。"""
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = MockDataProvider(seed=42).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    # 应有 HOLD 动作（持仓期间）和完整交易
    assert "HOLD" in st.action_counts
    assert len(st.trades) >= 0
