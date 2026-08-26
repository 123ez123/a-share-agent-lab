"""持仓状态机测试：HOLD/ADD/REDUCE/SELL/CANCEL 完整动作。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.models import PositionContext
from ashare_agent.price_action.backtest_engine import run_full_backtest, PositionTracker


def _bars(n=300, start=10.0, up=True):
    bars = []
    p = start
    for i in range(n):
        o = p
        c = p * (1.02 if up else 0.98)
        h = max(o, c) * 1.01
        l = min(o, c) * 0.99
        bars.append(BarData(symbol="600519.SH", dt=f"2023-{i//28+1:02d}-{i%28+1:02d}",
                            open=o, high=h, low=l, close=c, volume=1000+i, amount=(1000+i)*c,
                            adjust_factor=1.0, source=DataSource.MOCK))
        p = c
    return bars


def test_flat_can_buy_but_not_sell():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    pos = PositionContext(state="FLAT")
    a = agent.analyze(bars, pos)
    # 空仓：只能是 WATCH 或 BUY，不能 SELL/HOLD/ADD/REDUCE
    assert a.action in ("WATCH", "BUY")


def test_long_t1_locked_cannot_sell():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    pos = PositionContext(state="LONG_T1_LOCKED", quantity=100, available_quantity=0,
                          average_cost=10.0, entry_invalidation_price=9.0)
    a = agent.analyze(bars, pos)
    assert a.action == "HOLD"  # T+1 锁定只能 HOLD
    assert "EN06" in a.method_rule_ids


def test_long_available_holds_not_watch():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=10.0, entry_invalidation_price=9.0)
    a = agent.analyze(bars, pos)
    # 持仓状态不能输出 WATCH，只能是 HOLD/ADD/REDUCE/SELL
    assert a.action in ("HOLD", "ADD", "REDUCE", "SELL")


def test_sell_when_below_invalidation():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    # 让最后一根收盘跌破失效位
    bars[-1] = BarData(symbol="600519.SH", dt="2023-99-01", open=8.5, high=8.6, low=8.4, close=8.5,
                       volume=1000, amount=8500, adjust_factor=1.0, source=DataSource.MOCK)
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=10.0, entry_invalidation_price=9.0)
    a = agent.analyze(bars, pos)
    assert a.action == "SELL"
    assert any("EX0" in r for r in a.method_rule_ids)


def test_no_add_when_loss():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=100.0, unrealized_return=-0.1, entry_invalidation_price=9.0)
    a = agent.analyze(bars, pos)
    assert a.action != "ADD"  # 亏损不能加仓


def test_full_backtest_produces_complete_trades():
    agent = PriceActionAgent(min_warmup_bars=20)
    # 用有波动的 Mock 数据（真实数据源）触发完整交易
    from ashare_agent.datafeeds.provider import MockDataProvider
    bars = MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    # 完整回放应产生 action 多样性
    assert st.action_counts  # 非空
    # 有持仓状态的动作（Mock 有波动，会触发建仓/持仓/退出）
    assert any(k in st.action_counts for k in ("HOLD", "SELL", "ADD", "REDUCE"))


def test_same_bar_single_primary_setup():
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = _bars(50)
    a = agent.analyze(bars, PositionContext(state="FLAT"))
    # primary_setup 要么 None 要么单一信号，不能多个
    assert a.primary_setup is None or isinstance(a.primary_setup, str)
    assert isinstance(a.secondary_evidence, list)


def test_position_tracker_state_transitions():
    tracker = PositionTracker()
    assert tracker.state == "FLAT"
    tracker.state = "PENDING_ENTRY"
    tracker.state = "LONG_T1_LOCKED"
    tracker.quantity = 100
    tracker.state = "LONG_AVAILABLE"
    tracker.available_quantity = 100
    ctx = tracker.to_context([_bars(1)[0]])
    assert ctx.state == "LONG_AVAILABLE"
    assert ctx.quantity == 100
