"""时间滚动（walk-forward）验证。

禁止只做一次训练集/验证集切分。按配置将时间序列切分为多个滚动窗口，
对每个窗口分别回测，输出逐窗口对比，判断候选是否只在单一行情阶段有效。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ashare_agent.schemas.models import BarData
from ashare_agent.strategy.backtest import run_backtest, BacktestResult


@dataclass
class WalkForwardConfig:
    train_len: int = 400       # 训练窗口 bar 数
    val_len: int = 100         # 验证窗口 bar 数
    step_len: int = 100        # 步进 bar 数
    min_stocks: int = 1
    min_trades: int = 30
    min_episodes: int = 1


@dataclass
class WindowResult:
    window_index: int
    train_start: str
    val_start: str
    val_end: str
    candidate: Optional[BacktestResult] = None
    active: Optional[BacktestResult] = None
    candidate_better: Optional[bool] = None
    candidate_worse: Optional[bool] = None


@dataclass
class WalkForwardReport:
    windows: List[WindowResult] = field(default_factory=list)
    status: str = "INSUFFICIENT_SAMPLE"
    total_windows: int = 0
    windows_candidate_better: int = 0
    windows_candidate_worse: int = 0
    reason: str = ""
    stocks_covered: int = 0  # 参与验证的股票数


def run_walk_forward_multi(
    bars_by_symbol: List[List[BarData]],
    candidate_params: Dict[str, float],
    active_params: Dict[str, float],
    config: WalkForwardConfig,
) -> WalkForwardReport:
    """对多只股票分别运行 walk-forward，汇总所有窗口。

    禁止把多只股票行情合并成单一序列（会导致跨股票价格跳变产生虚假收益）。
    """
    all_windows: List[WindowResult] = []
    stocks_covered = 0
    for bars in bars_by_symbol:
        if len(bars) < config.train_len + config.val_len:
            continue
        stocks_covered += 1
        idx = 0
        while idx + config.train_len + config.val_len <= len(bars):
            train_seg = bars[idx: idx + config.train_len]
            val_seg = bars[idx + config.train_len: idx + config.train_len + config.val_len]
            cand = run_backtest(val_seg, candidate_params, min_trades=1)
            act = run_backtest(val_seg, active_params, min_trades=1)
            better = None
            worse = None
            if cand.executable and act.executable:
                cand_score = cand.excess_return_pct + (cand.sharpe or 0) * 10
                act_score = act.excess_return_pct + (act.sharpe or 0) * 10
                better = cand_score > act_score
                worse = cand_score < act_score
            all_windows.append(WindowResult(
                window_index=len(all_windows),
                train_start=train_seg[0].dt if train_seg else "",
                val_start=val_seg[0].dt if val_seg else "",
                val_end=val_seg[-1].dt if val_seg else "",
                candidate=cand, active=act,
                candidate_better=better, candidate_worse=worse,
            ))
            idx += config.step_len

    if not all_windows:
        return WalkForwardReport(status="INSUFFICIENT_SAMPLE", reason="无有效窗口", stocks_covered=stocks_covered)

    total = len(all_windows)
    better_count = sum(1 for w in all_windows if w.candidate_better)
    worse_count = sum(1 for w in all_windows if w.candidate_worse)
    status = "OK" if total >= 3 else "INSUFFICIENT_SAMPLE"
    return WalkForwardReport(
        windows=all_windows,
        status=status,
        total_windows=total,
        windows_candidate_better=better_count,
        windows_candidate_worse=worse_count,
        reason="" if status == "OK" else f"窗口数 {total} < 3，样本不足",
        stocks_covered=stocks_covered,
    )


def run_walk_forward(
    bars: List[BarData],
    candidate_params: Dict[str, float],
    active_params: Dict[str, float],
    config: WalkForwardConfig,
) -> WalkForwardReport:
    """对候选与 active 在多个滚动时间窗口上分别回测。"""
    if len(bars) < config.train_len + config.val_len:
        return WalkForwardReport(status="INSUFFICIENT_SAMPLE", reason=f"数据不足：{len(bars)} < {config.train_len + config.val_len}")

    windows: List[WindowResult] = []
    idx = 0
    wi = 0
    while idx + config.train_len + config.val_len <= len(bars):
        train_seg = bars[idx: idx + config.train_len]
        val_seg = bars[idx + config.train_len: idx + config.train_len + config.val_len]

        cand = run_backtest(val_seg, candidate_params, min_trades=1)
        act = run_backtest(val_seg, active_params, min_trades=1)

        better = None
        worse = None
        if cand.executable and act.executable:
            # 比较：费用后超额收益 + Sharpe
            cand_score = cand.excess_return_pct + (cand.sharpe or 0) * 10
            act_score = act.excess_return_pct + (act.sharpe or 0) * 10
            better = cand_score > act_score
            worse = cand_score < act_score

        windows.append(WindowResult(
            window_index=wi,
            train_start=train_seg[0].dt if train_seg else "",
            val_start=val_seg[0].dt if val_seg else "",
            val_end=val_seg[-1].dt if val_seg else "",
            candidate=cand, active=act,
            candidate_better=better, candidate_worse=worse,
        ))
        wi += 1
        idx += config.step_len

    if not windows:
        return WalkForwardReport(status="INSUFFICIENT_SAMPLE", reason="无有效窗口")

    total = len(windows)
    better_count = sum(1 for w in windows if w.candidate_better)
    worse_count = sum(1 for w in windows if w.candidate_worse)

    status = "OK" if total >= 3 else "INSUFFICIENT_SAMPLE"
    return WalkForwardReport(
        windows=windows,
        status=status,
        total_windows=total,
        windows_candidate_better=better_count,
        windows_candidate_worse=worse_count,
        reason="" if status == "OK" else f"窗口数 {total} < 3，样本不足",
    )
