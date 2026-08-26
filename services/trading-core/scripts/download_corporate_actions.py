"""下载 102 只股票 2024 企业行动（分红送转）真实数据。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import BaostockProvider, LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES


def _to_bs_code(symbol: str) -> str:
    s = symbol.lower()
    if s.endswith(".sh"):
        return "sh." + s.split(".")[0]
    if s.endswith(".sz"):
        return "sz." + s.split(".")[0]
    return s


def main():
    provider = BaostockProvider()
    main_store = LocalSqliteStore("data/market.db")
    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    print(f"股票池: {len(symbols)} 只")

    import baostock as bs
    bs.login()

    events = []
    for i, sym in enumerate(symbols):
        bs_code = _to_bs_code(sym)
        for attempt in range(3):
            try:
                rs = bs.query_dividend_data(code=bs_code, year="2024", yearType="report")
                if rs.error_code == "0":
                    while rs.error_code == "0" and rs.next():
                        row = rs.get_row_data()
                        events.append({
                            "symbol": sym,
                            "code": row[0],
                            "divid_plan_announce_date": row[3],
                            "divid_plan_date": row[4],
                            "regist_date": row[5],        # 股权登记日
                            "operate_date": row[6],        # 除权除息日
                            "pay_date": row[7],            # 派息日
                            "stock_market_date": row[8],   # 红股上市日
                            "cash_before_tax": float(row[9]) if row[9] else 0.0,
                            "cash_after_tax": float(row[10]) if row[10] else 0.0,
                            "stocks_ps": float(row[11]) if row[11] else 0.0,
                            "reserve_to_stock_ps": float(row[13]) if len(row) > 13 and row[13] else 0.0,
                            "source": "BAOSTOCK",
                            "downloaded_at": datetime.now().isoformat(),
                            "record_hash": hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).hexdigest()[:16],
                        })
                break
            except Exception as e:  # noqa: BLE001
                time.sleep(1)
        if (i + 1) % 20 == 0:
            print(f"进度 {i+1}/{len(symbols)}, 事件 {len(events)}", flush=True)

    bs.logout()

    # 统计
    cash_events = [e for e in events if e["cash_before_tax"] > 0]
    stock_events = [e for e in events if (e["stocks_ps"] + e["reserve_to_stock_ps"]) > 0]
    report = {
        "total_events": len(events),
        "cash_dividend_events": len(cash_events),
        "stock_distribution_events": len(stock_events),
        "affected_symbols": len({e["symbol"] for e in events}),
        "events": events,
    }
    with open("data/corporate_actions_2024.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "events"}, ensure_ascii=False, indent=2))
    print(f"事件总数: {len(events)}")


if __name__ == "__main__":
    main()
