"""裸K价格行为系统历史验证：统计各 setup 触发次数与决策分布。"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore, MARKET_DB
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.price_action.agent import PriceActionAgent


def main():
    store = LocalSqliteStore(MARKET_DB)
    agent = PriceActionAgent()

    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    print(f"股票池: {len(symbols)} 只")

    signal_counter = Counter()
    action_counter = Counter()
    structure_counter = Counter()
    setup_signals = Counter()  # 各 setup 触发

    total_decisions = 0
    for sym in symbols:
        bars = store.load_bars(sym, sources=PRODUCTION_SOURCES)
        if len(bars) < agent.min_warmup_bars:
            continue
        # 滑动窗口分析（每个满足预热的时间点）
        for i in range(agent.min_warmup_bars, len(bars)):
            window = bars[: i + 1]
            analysis = agent.analyze(window, None)
            signal_counter[analysis.signal.type] += 1
            action_counter[analysis.action] += 1
            structure_counter[analysis.market_structure.type] += 1
            if analysis.signal.location_valid and analysis.signal.type != "NONE":
                setup_signals[analysis.signal.type] += 1
            total_decisions += 1

    report = {
        "total_decisions": total_decisions,
        "stocks_covered": len([s for s in symbols if len(store.load_bars(s, sources=PRODUCTION_SOURCES)) >= agent.min_warmup_bars]),
        "signal_distribution": dict(signal_counter),
        "action_distribution": dict(action_counter),
        "market_structure_distribution": dict(structure_counter),
        "setup_triggers": dict(setup_signals),
    }
    os.makedirs("data", exist_ok=True)
    with open("data/pa_history_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
