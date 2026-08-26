"""2024 组合级验证（共享资金组合引擎，POST_HOC_PORTFOLIO_VALIDATION_2024）。"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.models import PositionContext
from ashare_agent.portfolio.shared_capital import SharedCapitalPortfolio


def main():
    main_store = LocalSqliteStore("data/market.db")
    oos_store = LocalSqliteStore("data/market_2024_2025.db")
    agent = PriceActionAgent()
    portfolio = SharedCapitalPortfolio()

    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)

    # 每只股票：2023预热 + 2024交易
    stock_bars = {}
    for sym in symbols:
        hist = [b for b in main_store.load_bars(sym, sources=PRODUCTION_SOURCES) if b.dt >= "2023-01-01"]
        oos = [b for b in oos_store.load_bars(sym) if "2024-01-01" <= b.dt <= "2024-12-31"]
        bars = hist + oos
        if len(bars) >= agent.min_warmup_bars + 10:
            stock_bars[sym] = bars

    # 收集 2024 所有交易日
    all_2024_dates = sorted({b.dt for bars in stock_bars.values() for b in bars if b.dt >= "2024-01-01"})

    # 每只股票的游标
    cursors = {sym: agent.min_warmup_bars - 1 for sym in stock_bars}

    for date in all_2024_dates:
        # 1. T+1 结算（新的一天）
        portfolio.settle_t_plus_1()

        # 2. 收集当日信号
        signals = []
        for sym, bars in stock_bars.items():
            idx = cursors[sym]
            # 推进游标到今天
            while idx + 1 < len(bars) and bars[idx + 1].dt <= date:
                idx += 1
            cursors[sym] = idx
            if bars[idx].dt != date:
                continue
            window = bars[: idx + 1]
            # 持仓状态
            pos = portfolio.positions.get(sym)
            pa_state = "LONG_AVAILABLE" if pos else "FLAT"
            pa_pos = PositionContext(
                state=pa_state,
                quantity=pos.quantity if pos else 0,
                available_quantity=pos.available_quantity if pos else 0,
                average_cost=pos.average_cost if pos else None,
            )
            analysis = agent.analyze(window, pa_pos)
            if analysis.action == "BUY" and analysis.signal.location_valid:
                signals.append({
                    "symbol": sym,
                    "setup": analysis.primary_setup,
                    "rr": analysis.reward_risk_ratio or 0,
                    "reaction_count": len(analysis.support_zones),
                    "volume": analysis.volume_confirmation.status,
                    "entry": bars[idx].close,
                    "stop": analysis.stop_plan.get("price") or bars[idx].close * 0.95,
                    "analysis": analysis,
                })
            elif analysis.action == "SELL" and pos:
                portfolio.execute_sell(sym, date, bars[idx].close, pos.available_quantity)

        # 3. 排序（质量分→盈亏比→反应次数→量能→代码）
        def sort_key(s):
            volume_score = {"CONFIRMED": 1, "NEUTRAL": 0, "CONFLICTING": -1}.get(s["volume"], 0)
            return (-volume_score, -(s["rr"] or 0), -s["reaction_count"], s["symbol"])

        signals.sort(key=sort_key)

        # 4. 执行新仓位
        equity = portfolio.total_equity()
        for sig in signals:
            ok, code, qty = portfolio.execute_buy(sig["symbol"], date, sig["entry"], sig["stop"], equity)
            equity = portfolio.total_equity()

        # 5. 收盘估值
        prices = {sym: bars[cursors[sym]].close for sym, bars in stock_bars.items() if bars[cursors[sym]].dt == date}
        portfolio.mark_to_market(date, prices)

    # 计算指标
    equity_curve = portfolio.equity_curve
    final_equity = equity_curve[-1] if equity_curve else portfolio.initial_cash
    total_return = (final_equity - portfolio.initial_cash) / portfolio.initial_cash * 100

    # 最大回撤
    peak = portfolio.initial_cash
    max_dd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        dd = (peak - e) / peak
        max_dd = max(max_dd, dd)

    # 日收益
    daily_returns = []
    for i in range(1, len(equity_curve)):
        if equity_curve[i-1] > 0:
            daily_returns.append((equity_curve[i] - equity_curve[i-1]) / equity_curve[i-1])

    def sharpe(returns):
        if len(returns) < 2:
            return 0.0
        mean = sum(returns) / len(returns)
        var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
        std = math.sqrt(var) if var > 0 else 0.0
        return mean / std * math.sqrt(252) if std > 0 else 0.0

    def sortino(returns):
        if len(returns) < 2:
            return 0.0
        downside = [min(0.0, r) for r in returns]
        mean = sum(returns) / len(returns)
        var = sum((d - mean) ** 2 for d in downside) / (len(returns) - 1)
        std = math.sqrt(var) if var > 0 else 0.0
        return mean / std * math.sqrt(252) if std > 0 else 0.0

    # 基准：等权买入持有
    benchmark_returns = []
    for sym, bars in stock_bars.items():
        first = next((b.close for b in bars if b.dt >= "2024-01-01"), None)
        last = next((b.close for b in reversed(bars) if b.dt <= "2024-12-31"), None)
        if first and last:
            benchmark_returns.append((last - first) / first * 100)
    benchmark_avg = sum(benchmark_returns) / len(benchmark_returns) if benchmark_returns else 0.0

    reject_codes = defaultdict(int)
    for r in portfolio.rejections:
        reject_codes[r.reason_code] += 1

    report = {
        "scope": "POST_HOC_PORTFOLIO_VALIDATION_2024",
        "initial_cash": portfolio.initial_cash,
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(total_return, 2),
        "annualized_return_pct": round(total_return, 2),  # 1年，年化≈总收益
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sharpe": round(sharpe(daily_returns), 3),
        "sortino": round(sortino(daily_returns), 3),
        "calmar": round(total_return / (max_dd * 100), 2) if max_dd > 0 else None,
        "volatility_pct": round(math.sqrt(sum((r - sum(daily_returns)/len(daily_returns))**2 for r in daily_returns)/(len(daily_returns)-1)) * math.sqrt(252) * 100, 2) if len(daily_returns) > 1 else 0,
        "trading_days": len(equity_curve),
        "max_positions_reached": max((s.position_count for s in portfolio.daily_snapshots), default=0),
        "avg_positions": round(sum(s.position_count for s in portfolio.daily_snapshots) / len(portfolio.daily_snapshots), 1) if portfolio.daily_snapshots else 0,
        "total_fee": round(portfolio.total_fee, 2),
        "rejection_counts": dict(reject_codes),
        "benchmark_equal_weight_pct": round(benchmark_avg, 2),
        "note": "组合政策在查看2024信号级结果后配置，POST_HOC，不得视为全新样本外",
    }

    os.makedirs("data", exist_ok=True)
    with open("data/portfolio_2024_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open("data/portfolio_2024_equity.json", "w", encoding="utf-8") as f:
        json.dump({"dates": [s.date for s in portfolio.daily_snapshots], "equity": equity_curve}, f)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
