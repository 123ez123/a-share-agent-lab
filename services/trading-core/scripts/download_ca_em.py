"""可恢复企业行动下载器（AKShare 东财接口），标准化+去重实施方案。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES

STATUS_FILE = "data/corporate_action_download_status.json"
NORMALIZED_FILE = "data/corporate_action_normalized.json"


def load_status():
    if os.path.exists(STATUS_FILE):
        with open(STATUS_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"stocks": {}}


def save_status(status):
    with open(STATUS_FILE, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)


def _to_str(v):
    """把任意值转为可 JSON 序列化的字符串。"""
    if v is None:
        return ""
    if isinstance(v, (int, float, str)):
        return str(v)
    return str(v)


def normalize(symbol, row, source="AKSHARE_EM"):
    """标准化东财分红记录。只处理实施方案。"""
    # 每10股 → 每股转换
    def per_share(v):
        try:
            return float(v) / 10.0 if v else 0.0
        except (ValueError, TypeError):
            return 0.0

    cash_10 = row.get("现金分红-现金分红比例")  # 每10股派息
    song_10 = row.get("送转股份-送股比例")
    zhuan_10 = row.get("送转股份-转股比例")

    # raw 转纯字符串，避免 date 对象无法 JSON 序列化
    raw_str = {k: _to_str(v) for k, v in row.items()}

    record = {
        "symbol": symbol,
        "announce_date": str(row.get("公告日期", "")),
        "report_period": str(row.get("报告期", "")),
        "progress": str(row.get("方案进度", "")),
        "regist_date": str(row.get("股权登记日", "")),
        "operate_date": str(row.get("除权除息日", "")),
        "pay_date": str(row.get("派息日", "")),
        "cash_per_10": float(cash_10) if cash_10 and cash_10 != "nan" else 0.0,
        "song_per_10": float(song_10) if song_10 and song_10 != "nan" else 0.0,
        "zhuan_per_10": float(zhuan_10) if zhuan_10 and zhuan_10 != "nan" else 0.0,
        "cash_per_share": per_share(cash_10),
        "song_per_share": per_share(song_10),
        "zhuan_per_share": per_share(zhuan_10),
        "source": source,
        "raw": raw_str,
        "downloaded_at": datetime.now().isoformat(),
        "record_hash": hashlib.sha256(json.dumps(raw_str, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16],
    }
    return record


def main():
    import akshare as ak
    main_store = LocalSqliteStore("data/market.db")
    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    status = load_status()
    normalized = []

    for i, sym in enumerate(symbols):
        code = sym.split(".")[0]  # 纯代码，无 SH/SZ
        # 断点续传
        if sym in status["stocks"] and status["stocks"][sym]["state"].startswith("SUCCESS"):
            # 已成功，跳过（但需重新加载 normalized）
            continue
        state = "FAILED_SOURCE"
        detail = ""
        for attempt in range(3):
            try:
                df = ak.stock_fhps_detail_em(symbol=code)
                if df is not None and len(df) > 0:
                    # 只保留实施方案
                    impl = df[df["方案进度"].astype(str).str.contains("实施", na=False)] if "方案进度" in df.columns else df
                    state = "SUCCESS_WITH_EVENTS" if len(impl) > 0 else "SUCCESS_NO_EVENTS"
                    detail = f"{len(df)}行, 实施{len(impl)}"
                    for _, row in impl.iterrows():
                        rec = normalize(sym, row.to_dict())
                        if rec["operate_date"] and rec["operate_date"].startswith("2024"):
                            normalized.append(rec)
                    break
                else:
                    state = "SUCCESS_NO_EVENTS"
                    break
            except Exception as e:  # noqa: BLE001
                state = "FAILED_SOURCE"
                detail = f"{type(e).__name__}: {str(e)[:80]}"
                time.sleep(1)
        status["stocks"][sym] = {"state": state, "detail": detail, "code": code}
        if (i + 1) % 20 == 0:
            save_status(status)
            print(f"进度 {i+1}/{len(symbols)}", flush=True)

    save_status(status)
    with open(NORMALIZED_FILE, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)

    # 统计
    from collections import Counter
    states = Counter(v["state"] for v in status["stocks"].values())
    print(f"完成: {len(symbols)} 只, 状态分布 {dict(states)}", flush=True)
    print(f"标准化2024事件: {len(normalized)}", flush=True)


if __name__ == "__main__":
    main()
