"""真实候选策略回测引擎。

对「可执行」候选规则（均线参数 / 成交量阈值 / 仓位上限 / 止损止盈）在相同行情上
运行确定性回测，从 orders / fills / equity curve 计算真实指标。

纯文本规则（无法转换为可执行逻辑）不会被伪造回测结果，而是标记为
REQUIRES_HUMAN_LABELING。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ashare_agent.schemas.models import BarData, DataSource


# 规则 dict 中可执行参数键（可编程入场/退出/仓位/风控条件）
EXECUTABLE_KEYS = {
    "position_limit_pct",   # 单票仓位上限 (0~1)
    "stop_loss_pct",        # 止损比例 (正数, 如 0.07)
    "take_profit_pct",      # 止盈比例
    "entry_ma_short",       # 入场短期均线周期
    "entry_ma_long",        # 入场长期均线周期
    "volume_confirm_mult",  # 放量确认倍数
    "max_total_position_pct",  # 总仓位上限
}


@dataclass
class BacktestResult:
    executable: bool
    total_return_pct: float = 0.0
    benchmark_return_pct: float = 0.0
    excess_return_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe: Optional[float] = None
    sortino: Optional[float] = None
    calmar: Optional[float] = None
    win_rate_pct: float = 0.0
    profit_loss_ratio: Optional[float] = None
    profit_factor: Optional[float] = None
    trade_count: int = 0
    turnover_pct: float = 0.0
    total_fee: float = 0.0
    unfilled_rate_pct: float = 0.0
    rule_violations: int = 0
    regime_breakdown: Dict[str, float] = field(default_factory=dict)
    equity_curve: List[float] = field(default_factory=list)
    status: str = "OK"
    reason: str = ""
    # 样本充足性
    sample_status: str = "OK"  # OK / INSUFFICIENT_SAMPLE
    sample_count: int = 0  # 完整交易数
    daily_return_count: int = 0  # 日收益序列长度


def extract_executable_params(rules: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """从规则 dict 提取可执行参数。若无任何可执行键，返回 None。"""
    params: Dict[str, float] = {}
    for key in EXECUTABLE_KEYS:
        # 规则可能是 {"EN01": {...}, ...} 结构，也可能是扁平结构
        candidates: List[Any] = []
        if key in rules:
            candidates.append(rules[key])
        for rule in rules.values():
            if isinstance(rule, dict) and key in rule:
                candidates.append(rule[key])
        for cand in candidates:
            if isinstance(cand, (int, float)) and not isinstance(cand, bool):
                params[key] = float(cand)
                break
    return params if params else None


def _compute_sharpe(returns: List[float]) -> Optional[float]:
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    std = math.sqrt(var) if var > 0 else 0.0
    if std == 0:
        return None
    return mean / std * math.sqrt(252)


def _compute_sortino(returns: List[float]) -> Optional[float]:
    if len(returns) < 2:
        return None
    downside = [min(0.0, r) for r in returns]
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    downside_std = math.sqrt(sum((d - mean) ** 2 for d in downside) / (len(returns) - 1)) if downside else 0.0
    if downside_std == 0:
        return None
    return mean / downside_std * math.sqrt(252)


def run_backtest(
    bars: List[BarData],
    params: Dict[str, float],
    initial_cash: float = 100000.0,
    commission_rate: float = 0.0003,
    min_commission: float = 5.0,
    stamp_duty: float = 0.0005,
    transfer_fee: float = 0.00001,
    min_trades: int = 30,
) -> BacktestResult:
    """在给定行情上按规则参数做确定性回测。

    Sharpe/Sortino 基于连续的日净值收益序列计算（含空仓日），而非交易级收益。
    样本不足（完整交易数 < min_trades）时返回 INSUFFICIENT_SAMPLE。
    """
    if not bars:
        return BacktestResult(executable=False, status="NO_DATA", reason="无行情数据")

    position_limit = params.get("position_limit_pct", 0.30)
    stop_loss = params.get("stop_loss_pct", 0.07)
    take_profit = params.get("take_profit_pct", 0.15)
    ma_short = int(params.get("entry_ma_short", 5))
    ma_long = int(params.get("entry_ma_long", 10))
    vol_mult = params.get("volume_confirm_mult", 1.0)

    cash = initial_cash
    shares = 0
    entry_price = 0.0
    total_fee = 0.0
    total_turnover_amount = 0.0
    trades: List[float] = []  # 每笔收益
    wins = 0
    equity_curve: List[float] = [initial_cash]
    peak = initial_cash
    max_dd = 0.0
    daily_returns: List[float] = []

    closes = [b.close for b in bars]
    volumes = [b.volume for b in bars]

    def ma(n: int, idx: int) -> Optional[float]:
        if idx + 1 < n:
            return None
        return sum(closes[idx + 1 - n: idx + 1]) / n

    prev_equity = initial_cash
    for i in range(1, len(bars)):
        close = closes[i]
        ma_s = ma(ma_short, i)
        ma_l = ma(ma_long, i)
        vol_ma5 = sum(volumes[max(0, i - 4): i + 1]) / min(i + 1, 5)

        # 入场：短期均线上穿长期均线 + 放量
        prev_ma_s = ma(ma_short, i - 1)
        prev_ma_l = ma(ma_long, i - 1)
        golden_cross = (prev_ma_s is not None and prev_ma_l is not None
                        and prev_ma_s <= prev_ma_l and ma_s is not None and ma_l is not None
                        and ma_s > ma_l)
        volume_confirm = bars[i].volume >= vol_ma5 * vol_mult

        if shares == 0 and golden_cross and volume_confirm:
            # 买入（按当日收盘价近似）
            budget = min(cash, initial_cash * position_limit)
            raw = int(budget / (close * (1 + commission_rate)))
            qty = (raw // 100) * 100
            if qty >= 100:
                cost = qty * close
                comm = max(cost * commission_rate, min_commission) + cost * transfer_fee
                cash -= cost + comm
                total_fee += comm
                total_turnover_amount += cost
                shares = qty
                entry_price = close

        elif shares > 0:
            # 止损/止盈
            pnl_pct = (close - entry_price) / entry_price
            if pnl_pct <= -stop_loss or pnl_pct >= take_profit:
                proceeds = shares * close
                comm = max(proceeds * commission_rate, min_commission) + proceeds * (transfer_fee + stamp_duty)
                cash += proceeds - comm
                total_fee += comm
                total_turnover_amount += proceeds
                ret = pnl_pct
                trades.append(ret)
                if ret > 0:
                    wins += 1
                shares = 0
                entry_price = 0.0

        equity = cash + shares * close
        equity_curve.append(equity)
        peak = max(peak, equity)
        dd = (peak - equity) / peak if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        if prev_equity > 0:
            daily_returns.append((equity - prev_equity) / prev_equity)
        prev_equity = equity

    # 强制平仓结算
    if shares > 0:
        close = closes[-1]
        proceeds = shares * close
        comm = max(proceeds * commission_rate, min_commission) + proceeds * (transfer_fee + stamp_duty)
        cash += proceeds - comm
        total_fee += comm
        ret = (close - entry_price) / entry_price
        trades.append(ret)
        if ret > 0:
            wins += 1
        equity_curve[-1] = cash

    final_equity = equity_curve[-1] if equity_curve else initial_cash
    total_return = (final_equity - initial_cash) / initial_cash * 100
    benchmark = (closes[-1] - closes[0]) / closes[0] * 100 if closes and closes[0] > 0 else 0.0
    excess = total_return - benchmark
    max_dd_pct = max_dd * 100

    sharpe = _compute_sharpe(daily_returns)
    sortino = _compute_sortino(daily_returns)
    calmar = (total_return / max_dd_pct) if max_dd_pct > 0 else None

    total_trades = len(trades)
    win_rate = (wins / total_trades * 100) if total_trades else 0.0
    gains = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]
    avg_gain = sum(gains) / len(gains) if gains else 0.0
    avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
    plr = (avg_gain / avg_loss) if avg_loss > 0 else None
    gross_profit = sum(gains)
    gross_loss = abs(sum(losses))
    pf = (gross_profit / gross_loss) if gross_loss > 0 else None
    # 换手率 = 累计成交额 / 初始资金
    turnover = (total_turnover_amount / initial_cash * 100) if initial_cash > 0 else 0.0

    # 样本充足性：完整交易数不足时标记 INSUFFICIENT_SAMPLE
    sample_status = "OK" if total_trades >= min_trades else "INSUFFICIENT_SAMPLE"

    return BacktestResult(
        executable=True,
        total_return_pct=round(total_return, 4),
        benchmark_return_pct=round(benchmark, 4),
        excess_return_pct=round(excess, 4),
        max_drawdown_pct=round(max_dd_pct, 4),
        sharpe=round(sharpe, 4) if sharpe is not None else None,
        sortino=round(sortino, 4) if sortino is not None else None,
        calmar=round(calmar, 4) if calmar is not None else None,
        win_rate_pct=round(win_rate, 2),
        profit_loss_ratio=round(plr, 4) if plr is not None else None,
        profit_factor=round(pf, 4) if pf is not None else None,
        trade_count=total_trades,
        turnover_pct=round(turnover, 4),
        total_fee=round(total_fee, 2),
        sample_status=sample_status,
        sample_count=total_trades,
        daily_return_count=len(daily_returns),
        equity_curve=equity_curve,
    )
