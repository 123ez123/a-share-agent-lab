"""补充巨潮真实派息日，匹配东财标准化事件，写入 pay_date + 质量标记。"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def main():
    import akshare as ak
    normalized = json.load(open("data/corporate_action_normalized.json", encoding="utf-8"))
    # 按 symbol + 除权日 建立索引
    cninfo_cache = {}
    status = {}

    for i, ev in enumerate(normalized):
        code = ev["symbol"].split(".")[0]
        ex_date = ev.get("operate_date", "")
        key = f"{code}_{ex_date}"

        if code not in cninfo_cache:
            # 下载巨潮（带重试）
            cninfo_cache[code] = None
            for attempt in range(3):
                try:
                    df = ak.stock_dividend_cninfo(symbol=code)
                    cninfo_cache[code] = df
                    status[code] = "SUCCESS"
                    break
                except Exception as e:  # noqa: BLE001
                    status[code] = f"FAILED_{type(e).__name__}"
                    time.sleep(1)

        df = cninfo_cache.get(code)
        pay_date = ""
        quality = "MISSING_PAY_DATE"

        if df is not None:
            for _, row in df.iterrows():
                ex = str(row.get("除权日", ""))
                pay = str(row.get("派息日", ""))
                if ex == ex_date and pay and pay not in ("nan", "None", "NaT"):
                    pay_date = pay
                    quality = "VERIFIED_CNINFO_PAY_DATE"
                    break

        if not pay_date:
            # 巨潮缺失派息日 → 用除权日模拟，标记质量
            pay_date = ex_date
            quality = "SIMULATED_EX_DATE_CASH_CREDIT"

        ev["pay_date"] = pay_date
        ev["pay_date_source"] = "CNINFO" if quality == "VERIFIED_CNINFO_PAY_DATE" else "SIMULATED"
        ev["pay_date_quality"] = quality

        if (i + 1) % 30 == 0:
            print(f"进度 {i+1}/{len(normalized)}", flush=True)

    # 保存
    with open("data/corporate_action_normalized.json", "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)

    # 统计
    verified = [e for e in normalized if e["pay_date_quality"] == "VERIFIED_CNINFO_PAY_DATE"]
    simulated = [e for e in normalized if e["pay_date_quality"] == "SIMULATED_EX_DATE_CASH_CREDIT"]
    missing = [e for e in normalized if e["pay_date_quality"] == "MISSING_PAY_DATE"]
    pay_diff_ex = [e for e in verified if e["pay_date"] != e["operate_date"]]

    report = {
        "total_events": len(normalized),
        "verified_pay_date": len(verified),
        "simulated_ex_date": len(simulated),
        "missing": len(missing),
        "pay_date_differs_from_ex_date": len(pay_diff_ex),
        "cninfo_status": status,
    }
    with open("data/pay_date_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "cninfo_status"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
