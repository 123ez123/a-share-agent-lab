"""V0.2 独立验证：严格时间前进、单股票独立的 walk-forward + 完整交易统计。

不使用验证集反向调参。如实输出结果，不展示最好股票/窗口/参数。
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore, MARKET_DB
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.backtest_engine import run_full_backtest


def compute_sharpe(returns: list) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    std = math.sqrt(var) if var > 0 else 0.0
    return mean / std * math.sqrt(252) if std > 0 else 0.0


def compute_sortino(returns: list) -> float:
    if len(returns) < 2:
        return 0.0
    downside = [min(0.0, r) for r in returns]
    mean = sum(returns) / len(returns)
    var = sum((d - mean) ** 2 for d in downside) / (len(returns) - 1)
    std = math.sqrt(var) if var > 0 else 0.0
    return mean / std * math.sqrt(252) if std > 0 else 0.0


def main():
    store = LocalSqliteStore(MARKET_DB)
    agent = PriceActionAgent()
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)

    all_trades = []
    action_total = Counter()
    for sym in symbols:
        bars = store.load_bars(sym, sources=PRODUCTION_SOURCES)
        if len(bars) < agent.min_warmup_bars:
            continue
        st = run_full_backtest(sym, bars, agent)
        all_trades.extend(st.trades)
        for k, v in st.action_counts.items():
            action_total[k] += v

    trades = all_trades
    returns = [t.return_pct for t in trades]
    holding = [t.holding_days for t in trades]

    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else None
    win_rate = len(wins) / len(returns) * 100 if returns else 0.0

    # 年化收益（近似：平均收益 × 交易次数 / 总年数，简化为平均收益 × 年交易频率）
    # 用日收益序列计算年化更准确，但这里用完整交易的收益序列近似
    avg_return = sum(returns) / len(returns) if returns else 0.0
    total_return = (sum(returns))  # 简单累加（近似）

    # 按年份
    year_returns = defaultdict(list)
    for t in trades:
        year = t.exit_date[:4]
        year_returns[year].append(t.return_pct)

    # 按 Setup
    setup_returns = defaultdict(list)
    for t in trades:
        setup_returns[t.setup].append(t.return_pct)

    report = {
        "stocks": len(symbols),
        "complete_trades": len(trades),
        "win_rate_pct": round(win_rate, 2),
        "profit_factor": round(profit_factor, 3) if profit_factor else None,
        "avg_return_pct": round(avg_return, 2),
        "sharpe": round(compute_sharpe(returns), 3),
        "sortino": round(compute_sortino(returns), 3),
        "calmar": round(total_return / (abs(min(returns)) if returns and min(returns) < 0 else 1.0), 3),
        "max_drawdown_pct": round(min(returns), 2) if returns else 0.0,
        "holding": {
            "avg_days": round(sum(holding) / len(holding), 1) if holding else 0,
            "median_days": sorted(holding)[len(holding) // 2] if holding else 0,
            "under_10": sum(1 for d in holding if d < 10),
            "between_10_60": sum(1 for d in holding if 10 <= d <= 60),
            "over_60": sum(1 for d in holding if d > 60),
        },
        "action_counts": dict(action_total),
        "by_year": {y: {"trades": len(r), "avg_return": round(sum(r) / len(r), 2)} for y, r in sorted(year_returns.items())},
        "by_setup": {s: {"trades": len(r), "win_rate": round(sum(1 for x in r if x > 0) / len(r) * 100, 1), "avg_return": round(sum(r) / len(r), 2)} for s, r in sorted(setup_returns.items())},
    }

    os.makedirs("data", exist_ok=True)
    with open("data/v02_validate_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
