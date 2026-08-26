"""2024-2025 数据质量检查：重复/乱序/OHLC错误/NaN/Infinity/停牌/复权因子。"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore

OOS_DB = "data/market_2024_2025.db"


def main():
    store = LocalSqliteStore(OOS_DB)
    symbols = store.list_saved_symbols()
    print(f"股票数: {len(symbols)}")

    total_bars = 0
    issues = Counter()
    per_symbol = {}
    dup_examples = []
    adj_factor_changes = Counter()

    for sym in symbols:
        bars = store.load_bars(sym)
        total_bars += len(bars)
        per_symbol[sym] = len(bars)
        dates = [b.dt for b in bars]

        # 重复日期
        dup = [d for d, c in Counter(dates).items() if c > 1]
        if dup:
            issues["duplicate_dates"] += len(dup)
            dup_examples.append((sym, dup[:2]))

        # 乱序
        if dates != sorted(dates):
            issues["date_out_of_order"] += 1

        for b in bars:
            # NaN/Infinity
            vals = [b.open, b.high, b.low, b.close, b.volume, b.amount]
            if any(isinstance(v, float) and (math.isnan(v) or math.isinf(v)) for v in vals):
                issues["nan_infinity"] += 1
            # 负价格/零价格
            if b.close <= 0 or b.open <= 0:
                issues["non_positive_price"] += 1
            # OHLC 逻辑
            if not (b.high >= max(b.open, b.close) and b.low <= min(b.open, b.close)):
                issues["ohlc_invalid"] += 1
            # 负成交量
            if b.volume < 0:
                issues["negative_volume"] += 1
            # 天文价格
            if b.close > 1e6:
                issues["astronomical_price"] += 1
            # 复权因子异常
            if b.adjust_factor <= 0:
                issues["invalid_adjust_factor"] += 1
            # 停牌（零成交量）
            if b.volume == 0:
                issues["zero_volume_suspended"] += 1
            # 复权因子变化
            adj_factor_changes[b.adjust_factor] += 1

    # 复权因子时间倒退检测
    adj_reversal = 0
    for sym in symbols:
        bars = store.load_bars(sym)
        prev = None
        for b in bars:
            if prev is not None and b.adjust_factor < prev:
                adj_reversal += 1
                break
            prev = b.adjust_factor

    report = {
        "total_symbols": len(symbols),
        "total_bars": total_bars,
        "per_symbol_bar_count": per_symbol,
        "issues": dict(issues),
        "duplicate_examples": dup_examples[:5],
        "adjust_factor_reversal_symbols": adj_reversal,
        "date_range": {
            "min": min((b.dt for s in symbols for b in store.load_bars(s)), default=None),
            "max": max((b.dt for s in symbols for b in store.load_bars(s)), default=None),
        },
        "pollution": {
            "corrupt_bars": issues["astronomical_price"] + issues["non_positive_price"] + issues["nan_infinity"],
        },
    }
    with open("data/2024_2025_quality_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
