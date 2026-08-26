"""批量下载研究股票池（≥100 只 A 股日K），支持断点续传、失败重试、进度与失败清单。

用法：
    .venv/Scripts/python.exe scripts/download_pool.py --count 100 --start 2019-01-01 --end 2023-12-31
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

# 确保可导入包
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import BaostockProvider, LocalSqliteStore, MARKET_DB
from ashare_agent.schemas.models import DataSource


def list_candidate_symbols(provider: BaostockProvider) -> list:
    """获取候选股票列表，覆盖主板/创业板/科创板，并包含 ST/退市股票。"""
    instruments = provider.list_instruments()
    symbols = [i["symbol"] for i in instruments]
    # 按板块分组
    main_board = [s for s in symbols if s.startswith(("600", "601", "603", "605", "000", "001", "002"))]
    chi_next = [s for s in symbols if s.startswith(("300", "301"))]
    star = [s for s in symbols if s.startswith(("688", "689"))]
    return main_board, chi_next, star


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--start", default="2019-01-01")
    parser.add_argument("--end", default="2023-12-31")
    parser.add_argument("--retries", type=int, default=2)
    args = parser.parse_args()

    provider = BaostockProvider()
    store = LocalSqliteStore(MARKET_DB)

    main_board, chi_next, star = list_candidate_symbols(provider)

    # 组合：主板为主，兼顾创业板与科创板，降低幸存者偏差
    pool = main_board[: int(args.count * 0.6)]
    pool += chi_next[: int(args.count * 0.25)]
    pool += star[: int(args.count * 0.15)]
    # 去重并补齐
    pool = list(dict.fromkeys(pool))
    if len(pool) < args.count:
        extra = [s for s in main_board + chi_next + star if s not in pool]
        pool += extra[: args.count - len(pool)]
    pool = pool[: args.count]

    already = set(store.list_saved_symbols(sources={DataSource.BAOSTOCK}))
    failed = []
    downloaded = 0

    for i, sym in enumerate(pool):
        # 断点续传：已下载的跳过
        if sym in already:
            print(f"[{i+1}/{len(pool)}] {sym} 已存在，跳过", flush=True)
            continue

        ok = False
        for attempt in range(args.retries + 1):
            try:
                # 每次前确保登录有效
                if not provider._logged_in:
                    provider._ensure_login()
                bars = provider.download_bars(sym, args.start, args.end)
                if bars:
                    saved, violations = store.save_bars(bars, validate=True)
                    if saved > 0 and not violations:
                        ok = True
                        downloaded += 1
                        break
                    else:
                        print(f"[{i+1}/{len(pool)}] {sym} 校验失败 violations={len(violations)}", flush=True)
                else:
                    print(f"[{i+1}/{len(pool)}] {sym} 无数据", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[{i+1}/{len(pool)}] {sym} 异常(attempt {attempt+1}): {e}", flush=True)
                time.sleep(1)
        if not ok:
            failed.append({"symbol": sym, "reason": "下载失败或无数据"})
        if (i + 1) % 10 == 0:
            print(f"进度: {i+1}/{len(pool)}, 已下载 {downloaded}, 失败 {len(failed)}", flush=True)

    # 写失败清单与进度
    report = {
        "generated_at": datetime.now().isoformat(),
        "target_count": len(pool),
        "downloaded": downloaded,
        "skipped_existing": len([s for s in pool if s in already]),
        "failed": failed,
    }
    os.makedirs("data", exist_ok=True)
    with open("data/pool_download_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n完成: 目标 {len(pool)}, 下载 {downloaded}, 已存在 {len([s for s in pool if s in already])}, 失败 {len(failed)}")
    print("报告: data/pool_download_report.json")


if __name__ == "__main__":
    main()
