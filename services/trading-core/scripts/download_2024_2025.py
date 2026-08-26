"""下载 2024-2025 真实数据到隔离数据库，支持断点续传、失败重试、失败清单。

严格隔离：2024 (OOS_VALIDATION_2024) 与 2025 (FINAL_HOLDOUT_2025)。
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import BaostockProvider, LocalSqliteStore
from ashare_agent.schemas.models import PRODUCTION_SOURCES

OOS_DB = "data/market_2024_2025.db"


def main():
    provider = BaostockProvider()
    store = LocalSqliteStore(OOS_DB)

    # 读取冻结股票池（102 只，从 market.db）
    main_store = LocalSqliteStore("data/market.db")
    symbols = main_store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    print(f"股票池: {len(symbols)} 只")

    already = set(store.list_saved_symbols())
    failed = []
    downloaded = 0

    for i, sym in enumerate(symbols):
        if sym in already:
            print(f"[{i+1}/{len(symbols)}] {sym} 已存在，跳过", flush=True)
            continue
        ok = False
        for attempt in range(3):
            try:
                # 2024 数据
                bars24 = provider.download_bars(sym, "2024-01-01", "2024-12-31")
                # 2025 数据
                bars25 = provider.download_bars(sym, "2025-01-01", "2025-12-31")
                all_bars = bars24 + bars25
                if all_bars:
                    saved, violations = store.save_bars(all_bars, validate=True)
                    if saved > 0 and not violations:
                        ok = True
                        downloaded += 1
                        break
                    else:
                        print(f"[{i+1}/{len(symbols)}] {sym} 校验失败 violations={len(violations)}", flush=True)
                else:
                    print(f"[{i+1}/{len(symbols)}] {sym} 无数据", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[{i+1}/{len(symbols)}] {sym} 异常(attempt {attempt+1}): {e}", flush=True)
                time.sleep(1)
        if not ok:
            failed.append({"symbol": sym, "reason": "下载失败或无数据"})
        if (i + 1) % 20 == 0:
            print(f"进度: {i+1}/{len(symbols)}, 下载 {downloaded}, 失败 {len(failed)}", flush=True)

    report = {
        "generated_at": datetime.now().isoformat(),
        "target_count": len(symbols),
        "downloaded": downloaded,
        "failed": failed,
        "db": OOS_DB,
    }
    with open("data/pool_2024_2025_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n完成: 目标 {len(symbols)}, 下载 {downloaded}, 失败 {len(failed)}", flush=True)


if __name__ == "__main__":
    main()
