"""2024 样本外信号级验证（冻结 V0.2 参数，一次性，不调参）。

预热用 2023 历史数据，交易区间严格 2024。
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.backtest_engine import run_full_backtest


def main():
    main_store = LocalSqliteStore("data/market.db")
    oos_store = LocalSqliteStore("data/market_2024_2025.db")
    agent = PriceActionAgent()  # 冻结参数：stop_buffer=0.005, account_risk=0.005

    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    print(f"股票池: {len(symbols)} 只")

    all_trades = []
    action_total = Counter()
    for sym in symbols:
        # 2023 预热 + 2024 交易
        hist = main_store.load_bars(sym, sources=PRODUCTION_SOURCES)
        hist_2023 = [b for b in hist if b.dt >= "2023-01-01"]
        oos = oos_store.load_bars(sym)
        oos_2024 = [b for b in oos if b.dt >= "2024-01-01" and b.dt <= "2024-12-31"]
        bars = hist_2023 + oos_2024
        if len(bars) < agent.min_warmup_bars + 10:
            continue
        st = run_full_backtest(sym, bars, agent)
        all_trades.extend(st.trades)
        for k, v in st.action_counts.items():
            action_total[k] += v

    trades = all_trades
    returns = [t.return_pct for t in trades]
    holding = [t.holding_days for t in trades]
    mfe = [t.mfe for t in trades]
    mae = [t.mae for t in trades]

    wins = [r for r in returns if r > 0]
    losses = [r for r in returns if r <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else None
    win_rate = len(wins) / len(returns) * 100 if returns else 0.0

    # bootstrap 置信区间（简单百分位法）
    import random
    rng = random.Random(42)
    bootstrap_means = []
    for _ in range(1000):
        sample = [rng.choice(returns) for _ in returns]
        bootstrap_means.append(sum(sample) / len(sample))
    bootstrap_means.sort()

    report = {
        "scope": "SIGNAL_LEVEL / NOT_A_DEPLOYABLE_PORTFOLIO_RETURN",
        "year": "2024",
        "stocks": len(symbols),
        "complete_trades": len(trades),
        "win_rate_pct": round(win_rate, 2),
        "profit_factor": round(profit_factor, 3) if profit_factor else None,
        "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else 0,
        "median_return_pct": round(sorted(returns)[len(returns)//2], 2) if returns else 0,
        "avg_holding_days": round(sum(holding) / len(holding), 1) if holding else 0,
        "median_holding_days": sorted(holding)[len(holding)//2] if holding else 0,
        "holding_distribution": {
            "under_10": sum(1 for d in holding if d < 10),
            "between_10_60": sum(1 for d in holding if 10 <= d <= 60),
            "over_60": sum(1 for d in holding if d > 60),
        },
        "avg_mfe_pct": round(sum(mfe) / len(mfe), 2) if mfe else 0,
        "avg_mae_pct": round(sum(mae) / len(mae), 2) if mae else 0,
        "action_counts": dict(action_total),
        "bootstrap_confidence_interval_pct": {
            "lower_2_5": round(bootstrap_means[25], 3) if bootstrap_means else None,
            "upper_97_5": round(bootstrap_means[974], 3) if bootstrap_means else None,
        },
        "portfolio_level": "BLOCKED_PORTFOLIO_POLICY_UNCONFIGURED",
    }
    os.makedirs("data", exist_ok=True)
    with open("data/oos_2024_signal_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
