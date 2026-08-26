"""完整价格行为交易回放验证（102 只股票，连续状态机）。"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore, MARKET_DB
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.backtest_engine import run_full_backtest, BacktestStats


def main():
    store = LocalSqliteStore(MARKET_DB)
    agent = PriceActionAgent()
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)

    agg = BacktestStats()
    for sym in symbols:
        bars = store.load_bars(sym, sources=PRODUCTION_SOURCES)
        if len(bars) < agent.min_warmup_bars:
            continue
        st = run_full_backtest(sym, bars, agent)
        for k, v in st.action_counts.items():
            agg.action_counts[k] = agg.action_counts.get(k, 0) + v
        agg.trades.extend(st.trades)
        for k, v in st.setup_counts.items():
            agg.setup_counts[k] = agg.setup_counts.get(k, 0) + v
        for k, v in st.exit_reasons.items():
            agg.exit_reasons[k] = agg.exit_reasons.get(k, 0) + v
        agg.total_candidates += st.total_candidates
        agg.rejected_profit_space += st.rejected_profit_space
        agg.rejected_volume += st.rejected_volume
        agg.rejected_risk += st.rejected_risk
        agg.raw_signal_count += st.raw_signal_count
        agg.qualified_setup_count += st.qualified_setup_count
        agg.order_created_count += st.order_created_count
        agg.order_cancelled_count += st.order_cancelled_count
        agg.order_expired_count += st.order_expired_count
        agg.order_filled_count += st.order_filled_count
        agg.watch_rejected_setup_count += st.watch_rejected_setup_count

    trades = agg.trades
    holding_days = [t.holding_days for t in trades]
    returns = [t.return_pct for t in trades]

    # 统计
    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 0 else None
    win_rate = round(len(wins) / len(returns) * 100, 1) if returns else 0.0

    report = {
        "stocks_covered": len(symbols),
        "action_counts": dict(agg.action_counts),
        "total_complete_trades": len(trades),
        "setup_candidate_counts": dict(agg.setup_counts),
        "exit_reasons": dict(agg.exit_reasons),
        "order_funnel": {
            "raw_signal_count": agg.raw_signal_count,
            "qualified_setup_count": agg.qualified_setup_count,
            "order_created_count": agg.order_created_count,
            "order_cancelled_count": agg.order_cancelled_count,
            "order_expired_count": agg.order_expired_count,
            "order_filled_count": agg.order_filled_count,
            "watch_rejected_setup_count": agg.watch_rejected_setup_count,
        },
        "rejected": {
            "profit_space": agg.rejected_profit_space,
            "volume": agg.rejected_volume,
            "risk": agg.rejected_risk,
        },
        "holding": {
            "avg_days": round(sum(holding_days) / len(holding_days), 1) if holding_days else 0,
            "median_days": sorted(holding_days)[len(holding_days)//2] if holding_days else 0,
            "under_10_days": sum(1 for d in holding_days if d < 10),
            "between_10_60": sum(1 for d in holding_days if 10 <= d <= 60),
            "over_60_days": sum(1 for d in holding_days if d > 60),
        },
        "performance": {
            "win_rate_pct": win_rate,
            "profit_factor": profit_factor,
            "avg_return_pct": round(sum(returns)/len(returns), 2) if returns else 0,
            "max_return_pct": round(max(returns), 2) if returns else 0,
            "min_return_pct": round(min(returns), 2) if returns else 0,
        },
        "setup_trade_stats": _setup_trade_stats(trades),
    }

    os.makedirs("data", exist_ok=True)
    with open("data/pa_full_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def _setup_trade_stats(trades):
    from collections import defaultdict
    by_setup = defaultdict(list)
    for t in trades:
        by_setup[t.setup].append(t.return_pct)
    result = {}
    for setup, rets in by_setup.items():
        wins = [r for r in rets if r > 0]
        result[setup] = {
            "trade_count": len(rets),
            "win_rate_pct": round(len(wins) / len(rets) * 100, 1) if rets else 0,
            "avg_return_pct": round(sum(rets) / len(rets), 2) if rets else 0,
        }
    return result


if __name__ == "__main__":
    main()
