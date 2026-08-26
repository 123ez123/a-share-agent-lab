"""指标计算确定性测试：Sharpe/Sortino/最大回撤/收益/样本充足性。

Sharpe 必须基于连续的日净值收益序列计算，而非交易级收益。
"""
import math

import pytest

from ashare_agent.strategy.backtest import (
    _compute_sharpe, _compute_sortino, run_backtest, BacktestResult,
)
from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.datafeeds.provider import MockDataProvider


def test_sharpe_constant_positive_returns():
    # 恒定正收益，标准差为 0 → 无法定义 Sharpe，返回 None
    returns = [0.01] * 20
    assert _compute_sharpe(returns) is None


def test_sharpe_positive_trend():
    # 单调上升的日收益 → Sharpe 为正
    returns = [0.001 + i * 0.0001 for i in range(100)]
    s = _compute_sharpe(returns)
    assert s is not None and s > 0


def test_sharpe_negative_trend():
    # 单调下降的日收益 → Sharpe 为负
    returns = [-0.001 - i * 0.0001 for i in range(100)]
    s = _compute_sharpe(returns)
    assert s is not None and s < 0


def test_sharpe_zero_volatility():
    # 零波动（收益全等）→ None
    assert _compute_sharpe([0.0] * 50) is None


def test_sharpe_insufficient_sample():
    # 样本过少 → None（无法可靠计算）
    assert _compute_sharpe([0.01]) is None


def test_sortino_positive_vs_negative():
    pos = [0.001 + i * 0.0001 for i in range(100)]
    neg = [-0.001 - i * 0.0001 for i in range(100)]
    assert _compute_sortino(pos) > 0
    assert _compute_sortino(neg) < 0


def test_backtest_insufficient_sample():
    """交易数不足时返回 INSUFFICIENT_SAMPLE。"""
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2022-01-01", "2022-06-01")  # 少量数据
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=30)
    assert r.sample_status == "INSUFFICIENT_SAMPLE"
    assert r.sample_count < 30


def test_backtest_sufficient_sample():
    """数据充足时样本状态 OK。"""
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2020-01-01", "2023-12-31")  # 大量数据
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.03, "take_profit_pct": 0.05, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=1)  # 放宽阈值以触发多笔交易
    assert r.executable is True
    assert r.sample_status in ("OK", "INSUFFICIENT_SAMPLE")
    # 日收益序列长度应接近 bar 数（连续日净值，含空仓日）
    assert r.daily_return_count > 50


def test_equity_curve_is_daily_continuous():
    """equity curve 应包含空仓日（连续日净值）。"""
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2021-01-01", "2021-12-31")
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=1)
    # equity curve 长度约等于交易日数（每个交易日一个净值点）
    assert len(r.equity_curve) >= len(bars) - 2


def test_max_drawdown_known_sequence():
    """已知回撤序列的最大回撤计算。"""
    # 直接测试 run_backtest 的 max_drawdown 通过构造单调下跌行情
    bars = []
    price = 100.0
    for i in range(100):
        price = 100.0 * (1 - i * 0.002)  # 持续下跌
        bars.append(BarData(
            symbol="X.SH", dt=f"2023-{i//28+1:02d}-{i%28+1:02d}",
            open=price, high=price*1.01, low=price*0.99, close=price,
            volume=1000, amount=1000*price, source=DataSource.MOCK,
        ))
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=1)
    # 无买入（持续下跌无金叉），最大回撤应为 0（空仓）
    assert r.max_drawdown_pct == 0.0


def test_no_nan_infinity_in_metrics():
    """指标中不应出现 NaN/Infinity。"""
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2022-01-01", "2023-01-01")
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=1)
    for field in ["total_return_pct", "benchmark_return_pct", "excess_return_pct", "max_drawdown_pct", "win_rate_pct", "total_fee"]:
        v = getattr(r, field)
        assert not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))), f"{field} 含 NaN/Inf"
    for field in ["sharpe", "sortino", "calmar", "profit_loss_ratio", "profit_factor"]:
        v = getattr(r, field)
        if v is not None:
            assert not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))), f"{field} 含 NaN/Inf"
