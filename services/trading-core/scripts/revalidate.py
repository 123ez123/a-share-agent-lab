"""对 V1.0 与 V1.2 用相同条件重新验证（walk-forward + 晋级门槛）。"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ashare_agent.datafeeds.provider import LocalSqliteStore, MARKET_DB
from ashare_agent.schemas.models import PRODUCTION_SOURCES
from ashare_agent.strategy.manager import StrategyVersionManager
from ashare_agent.strategy.backtest import extract_executable_params
from ashare_agent.strategy.walkforward import run_walk_forward, WalkForwardConfig
from ashare_agent.strategy.promotion import evaluate_promotion, PromotionGateConfig


def main():
    store = LocalSqliteStore(MARKET_DB)
    manager = StrategyVersionManager()

    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    print(f"股票池: {len(symbols)} 只")

    # 合并所有股票行情（按时间排序）
    bars = []
    for s in symbols:
        bars.extend(store.load_bars(s, sources=PRODUCTION_SOURCES))
    bars = sorted(bars, key=lambda b: (b.dt, b.symbol))
    print(f"总 bar 数: {len(bars)}")

    versions = {v.version_tag: v for v in manager.list_versions()}
    result = {}

    # 找到 V1.0 和 V1.2
    for tag in ["V1.0", "V1.2"]:
        v = versions.get(tag)
        if not v:
            print(f"{tag} 不存在，跳过")
            continue
        params = extract_executable_params(v.rules)
        result[tag] = {
            "version_id": v.version_id,
            "executable": params is not None,
            "validation_status": v.validation_status,
            "params": params,
        }

    # walk-forward 对比
    v10 = versions.get("V1.0")
    v12 = versions.get("V1.2")
    if v10 and v12:
        p10 = extract_executable_params(v10.rules)
        p12 = extract_executable_params(v12.rules)
        if p10 and p12:
            cfg = WalkForwardConfig(train_len=300, val_len=60, step_len=60)
            wf = run_walk_forward(bars, p12, p10, cfg)
            result["walk_forward"] = {
                "status": wf.status,
                "total_windows": wf.total_windows,
                "candidate_better": wf.windows_candidate_better,
                "candidate_worse": wf.windows_candidate_worse,
                "windows": [
                    {
                        "window": w.window_index,
                        "val_start": w.val_start,
                        "val_end": w.val_end,
                        "candidate_excess": w.candidate.excess_return_pct if w.candidate else None,
                        "active_excess": w.active.excess_return_pct if w.active else None,
                        "candidate_sharpe": w.candidate.sharpe if w.candidate else None,
                        "active_sharpe": w.active.sharpe if w.active else None,
                        "candidate_better": w.candidate_better,
                    }
                    for w in wf.windows
                ],
            }
            # 晋级门槛
            from ashare_agent.strategy.backtest import run_backtest
            # 用最近一个验证窗口的数据做单次回测
            if wf.windows:
                last = wf.windows[-1]
                cand_res = last.candidate
                act_res = last.active
                verdict = evaluate_promotion(
                    cand_res, act_res, wf, p12, p10, PromotionGateConfig(),
                )
                result["promotion_verdict"] = {
                    "status": verdict.status,
                    "reasons": verdict.reasons,
                    "checks": verdict.checks,
                }

    out_path = "data/revalidation_report.json"
    os.makedirs("data", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n报告: {out_path}")


if __name__ == "__main__":
    main()
