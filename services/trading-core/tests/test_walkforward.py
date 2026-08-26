"""walk-forward 验证与策略晋级门槛测试。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.datafeeds.provider import MockDataProvider
from ashare_agent.strategy.walkforward import run_walk_forward, WalkForwardConfig
from ashare_agent.strategy.promotion import evaluate_promotion, PromotionGateConfig
from ashare_agent.strategy.backtest import run_backtest


def _bars(n=600):
    provider = MockDataProvider(seed=7)
    return provider.download_bars("600519.SH", "2020-01-01", "2023-12-31")[:n]


def test_walk_forward_runs_multiple_windows():
    bars = _bars(600)
    cfg = WalkForwardConfig(train_len=300, val_len=60, step_len=60)
    cand = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    act = {"position_limit_pct": 0.3, "stop_loss_pct": 0.07, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    report = run_walk_forward(bars, cand, act, cfg)
    assert report.total_windows >= 3, f"窗口数 {report.total_windows} < 3"
    assert report.status == "OK"


def test_walk_forward_insufficient_data():
    bars = _bars(100)
    cfg = WalkForwardConfig(train_len=300, val_len=60, step_len=60)
    cand = {"position_limit_pct": 0.3}
    act = {"position_limit_pct": 0.3}
    report = run_walk_forward(bars, cand, act, cfg)
    assert report.status == "INSUFFICIENT_SAMPLE"


def test_promotion_insufficient_sample():
    provider = MockDataProvider(seed=7)
    bars = provider.download_bars("600519.SH", "2022-01-01", "2022-06-01")  # 少量数据
    params = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    r = run_backtest(bars, params, min_trades=30)
    verdict = evaluate_promotion(r, None, None, params, params)
    assert verdict.status == "INSUFFICIENT_SAMPLE"


def test_promotion_requires_majority_windows():
    """窗口数不足时不能晋级。"""
    cand_result = run_backtest(_bars(100), {"position_limit_pct": 0.3, "stop_loss_pct": 0.05}, min_trades=1)
    verdict = evaluate_promotion(cand_result, cand_result, None, {}, {})
    assert verdict.status in ("INSUFFICIENT_SAMPLE", "REJECT")


def test_promotion_position_inflation_rejected():
    """靠提高仓位增加收益应被拒绝。"""
    cand = {"position_limit_pct": 0.8, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    act = {"position_limit_pct": 0.3, "stop_loss_pct": 0.05, "take_profit_pct": 0.15, "entry_ma_short": 5, "entry_ma_long": 10}
    cfg = PromotionGateConfig(max_position_increase_pct=0.10)
    # 构造一个假的可执行结果 + walk-forward 报告，直接测试仓位检查
    from ashare_agent.strategy.backtest import BacktestResult
    from ashare_agent.strategy.walkforward import WalkForwardReport, WindowResult
    cand_res = BacktestResult(executable=True, trade_count=40, sample_status="OK", sample_count=40, max_drawdown_pct=10.0, excess_return_pct=20.0, sharpe=1.0)
    act_res = BacktestResult(executable=True, trade_count=40, sample_status="OK", sample_count=40, max_drawdown_pct=8.0, excess_return_pct=10.0, sharpe=0.5)
    wf = WalkForwardReport(
        windows=[WindowResult(window_index=i, train_start="", val_start="", val_end="", candidate_better=True, candidate_worse=False) for i in range(4)],
        status="OK", total_windows=4, windows_candidate_better=4, windows_candidate_worse=0,
    )
    verdict = evaluate_promotion(cand_res, act_res, wf, cand, act, cfg)
    assert verdict.status == "REJECT"
    assert any("仓位" in r for r in verdict.reasons)
