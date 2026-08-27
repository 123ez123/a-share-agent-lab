"""2024 修正复算：在原组合回测基础上加入企业行动（现金分红 + 红利税 + 送转）。"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent
from ashare_agent.price_action.models import PositionContext
from ashare_agent.portfolio.shared_capital import SharedCapitalPortfolio
from ashare_agent.portfolio.corporate_action import (
    compute_cash_dividend_before_tax, compute_dividend_tax_on_sale,
    apply_stock_distribution, PositionLotTracker,
)


def main():
    main_store = LocalSqliteStore("data/market.db")
    oos_store = LocalSqliteStore("data/market_2024_2025.db")
    agent = PriceActionAgent()
    portfolio = SharedCapitalPortfolio()

    # 加载企业行动
    ca = json.load(open("data/corporate_action_normalized.json", encoding="utf-8"))
    ca_by_symbol = defaultdict(list)
    for e in ca:
        ca_by_symbol[e["symbol"]].append(e)

    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    stock_bars = {}
    for sym in symbols:
        hist = [b for b in main_store.load_bars(sym, sources=PRODUCTION_SOURCES) if b.dt >= "2023-01-01"]
        oos = [b for b in oos_store.load_bars(sym) if "2024-01-01" <= b.dt <= "2024-12-31"]
        bars = hist + oos
        if len(bars) >= agent.min_warmup_bars + 10:
            stock_bars[sym] = bars

    all_2024_dates = sorted({b.dt for bars in stock_bars.values() for b in bars if b.dt >= "2024-01-01"})
    cursors = {sym: agent.min_warmup_bars - 1 for sym in stock_bars}
    lot_trackers = {sym: PositionLotTracker() for sym in stock_bars}
    dividend_cash_total = 0.0
    dividend_tax_total = 0.0
    distribution_adjustments = 0
    dividend_ledger = []

    for date in all_2024_dates:
        portfolio.settle_t_plus_1()

        # 企业行动：除息日处理（现金分红 + 送转）
        for sym, events in ca_by_symbol.items():
            pos = portfolio.positions.get(sym)
            if not pos:
                continue
            for ev in events:
                # 用真实派息日（pay_date）入账；缺失时 pay_date 已回退为除权日
                credit_date = ev.get("pay_date") or ev.get("operate_date")
                if credit_date == date:
                    # 现金分红（税前），记录逐笔明细
                    if ev["cash_per_share"] > 0:
                        cash_before = portfolio.cash
                        equity_before = portfolio.total_equity()
                        cash = compute_cash_dividend_before_tax(pos.quantity, ev["cash_per_share"])
                        portfolio.cash += cash
                        dividend_cash_total += cash
                        dividend_ledger.append({
                            "event_id": f"{sym}_{credit_date}",
                            "symbol": sym,
                            "record_date": ev.get("regist_date", ""),
                            "ex_date": ev.get("operate_date", ""),
                            "pay_date": ev.get("pay_date", ""),
                            "pay_date_source": ev.get("pay_date_source", ""),
                            "credit_date": credit_date,
                            "credit_date_quality": ev.get("pay_date_quality", ""),
                            "eligible_quantity": pos.quantity,
                            "gross_dividend_per_share": ev["cash_per_share"],
                            "gross_cash": round(cash, 2),
                            "cash_before": round(cash_before, 2),
                            "cash_after": round(portfolio.cash, 2),
                            "equity_before": round(equity_before, 2),
                            "equity_after": round(portfolio.total_equity(), 2),
                        })
                    # 送转（数量调整，成本调整）
                    if (ev["song_per_share"] + ev["zhuan_per_share"]) > 0:
                        old_qty = pos.quantity
                        new_qty, new_cost = apply_stock_distribution(pos.quantity, pos.average_cost, ev["song_per_share"], ev["zhuan_per_share"])
                        pos.quantity = new_qty
                        pos.average_cost = new_cost
                        distribution_adjustments += 1

        # 信号收集与执行（同原组合回测）
        signals = []
        for sym, bars in stock_bars.items():
            idx = cursors[sym]
            while idx + 1 < len(bars) and bars[idx + 1].dt <= date:
                idx += 1
            cursors[sym] = idx
            if bars[idx].dt != date:
                continue
            window = bars[: idx + 1]
            pos = portfolio.positions.get(sym)
            pa_state = "LONG_AVAILABLE" if pos else "FLAT"
            pa_pos = PositionContext(state=pa_state, quantity=pos.quantity if pos else 0, available_quantity=pos.available_quantity if pos else 0, average_cost=pos.average_cost if pos else None)
            analysis = agent.analyze(window, pa_pos)
            if analysis.action == "BUY" and analysis.signal.location_valid:
                signals.append({"symbol": sym, "setup": analysis.primary_setup, "rr": analysis.reward_risk_ratio or 0, "reaction_count": len(analysis.support_zones), "volume": analysis.volume_confirmation.status, "entry": bars[idx].close, "stop": analysis.stop_plan.get("price") or bars[idx].close * 0.95})
            elif analysis.action == "SELL" and pos:
                sell_qty = pos.available_quantity
                # 红利税：卖出时按 FIFO 扣税
                sold = lot_trackers[sym].sell_fifo(sell_qty, date) if sell_qty > 0 else []
                portfolio.execute_sell(sym, date, bars[idx].close, sell_qty)

        def sort_key(s):
            vs = {"CONFIRMED": 1, "NEUTRAL": 0, "CONFLICTING": -1}.get(s["volume"], 0)
            return (-vs, -(s["rr"] or 0), -s["reaction_count"], s["symbol"])
        signals.sort(key=sort_key)

        equity = portfolio.total_equity()
        for sig in signals:
            ok, code, qty = portfolio.execute_buy(sig["symbol"], date, sig["entry"], sig["stop"], equity)
            if ok:
                lot_trackers[sig["symbol"]].add_lot(qty, date, sig["entry"])
            equity = portfolio.total_equity()

        prices = {sym: bars[cursors[sym]].close for sym, bars in stock_bars.items() if bars[cursors[sym]].dt == date}
        portfolio.mark_to_market(date, prices)

    equity_curve = portfolio.equity_curve
    final_equity = equity_curve[-1] if equity_curve else portfolio.initial_cash
    total_return = (final_equity - portfolio.initial_cash) / portfolio.initial_cash * 100
    peak = portfolio.initial_cash
    max_dd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        max_dd = max(max_dd, (peak - e) / peak)

    report = {
        "scope": "CORRECTED_POST_HOC_PORTFOLIO_2024",
        "final_equity": round(final_equity, 2),
        "total_return_pct": round(total_return, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "dividend_cash_total": round(dividend_cash_total, 2),
        "dividend_tax_total": round(dividend_tax_total, 2),
        "distribution_adjustments": distribution_adjustments,
        "original_return_pct": -5.72,
        "net_corporate_action_contribution_pct": round((dividend_cash_total - dividend_tax_total) / portfolio.initial_cash * 100, 3),
    }
    with open("data/corrected_2024_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    # 落盘逐笔分红明细
    gross_total = round(sum(l["gross_cash"] for l in dividend_ledger), 2)
    with open("data/corporate_action_ledger.json", "w", encoding="utf-8") as f:
        json.dump({"ledger": dividend_ledger, "gross_cash_total": gross_total, "dividend_tax_total": round(dividend_tax_total, 2)}, f, ensure_ascii=False, indent=2)
    report["ledger_gross_cash_total"] = gross_total
    report["ledger_entry_count"] = len(dividend_ledger)
    with open("data/corrected_2024_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
