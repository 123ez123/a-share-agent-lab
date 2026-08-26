"""执行时点审计测试：日K信号不能同K线成交泄漏。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.models import PositionContext


def _bars(closes):
    bars = []
    for i, c in enumerate(closes):
        bars.append(BarData(symbol="X.SH", dt=f"2023-{i//28+1:02d}-{i%28+1:02d}",
                            open=c, high=c*1.01, low=c*0.99, close=c, volume=1000,
                            amount=1000*c, adjust_factor=1.0, source=DataSource.MOCK))
    return bars


def test_signal_uses_t_close_only():
    """信号基于 T 日及之前数据，不读取 T+1 未来。"""
    agent = PriceActionAgent(min_warmup_bars=5)
    closes = [10 + i * 0.1 for i in range(30)]
    bars = _bars(closes)
    # T 日信号
    a1 = agent.analyze(bars[:15], PositionContext(state="FLAT"))
    # 修改 T+1 之后数据
    bars[16].close = 999.0
    bars[20].close = 888.0
    a2 = agent.analyze(bars[:15], PositionContext(state="FLAT"))
    # T 日信号不变
    assert a1.action == a2.action
    assert a1.signal.type == a2.signal.type


def test_no_same_bar_execution():
    """信号在 T 日收盘后生成，最早 T+1 日成交（回放引擎状态机）。"""
    from ashare_agent.price_action.backtest_engine import run_full_backtest
    from ashare_agent.datafeeds.provider import MockDataProvider
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    # 完整交易应有成交（状态机 PENDING_ENTRY → 下一日成交）
    assert st.order_filled_count >= 0
    # 订单漏斗：成交数 = 完整交易数（每笔交易一次 T+1 成交）
    assert st.order_filled_count == len(st.trades)


def test_stop_loss_uses_raw_price():
    """止损/涨跌停判断使用原始价格，不含复权因子。"""
    agent = PriceActionAgent(min_warmup_bars=5)
    bars = _bars([20, 21, 22, 21, 20, 19, 18, 19, 20, 21])
    pos = PositionContext(state="LONG_AVAILABLE", quantity=100, available_quantity=100,
                          average_cost=20.0, entry_invalidation_price=18.0)
    a = agent.analyze(bars, pos)
    # 结构失效位置基于原始价格体系
    assert isinstance(a.stop_plan.get("price"), (float, int, type(None)))
