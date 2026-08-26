"""策略晋级门槛（Promotion Gate）。

候选策略晋级必须同时满足多项条件，不能只用单一总收益判断。
样本不足时返回 INSUFFICIENT_SAMPLE，不显示「建议升级」。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ashare_agent.strategy.backtest import BacktestResult
from ashare_agent.strategy.walkforward import WalkForwardReport


@dataclass
class PromotionGateConfig:
    min_trades: int = 30
    min_windows: int = 3
    max_drawdown_degradation_pct: float = 5.0  # 最大回撤允许恶化的百分点
    max_position_increase_pct: float = 0.10    # 仓位提升上限（防止靠加仓增加收益）
    majority_threshold: float = 0.5            # 多数窗口不弱于 active


@dataclass
class PromotionVerdict:
    status: str  # APPROVE / REJECT / INSUFFICIENT_SAMPLE / REQUIRES_HUMAN_LABELING
    reasons: List[str] = field(default_factory=list)
    checks: Dict[str, bool] = field(default_factory=dict)


def evaluate_promotion(
    candidate_result: Optional[BacktestResult],
    active_result: Optional[BacktestResult],
    walk_forward: Optional[WalkForwardReport],
    candidate_params: Dict[str, float],
    active_params: Dict[str, float],
    config: Optional[PromotionGateConfig] = None,
    data_integrity_ok: bool = True,
    no_future_leak: bool = True,
) -> PromotionVerdict:
    """综合判断候选策略是否达到晋级门槛。"""
    cfg = config or PromotionGateConfig()
    reasons: List[str] = []
    checks: Dict[str, bool] = {}

    checks["no_future_leak"] = no_future_leak
    if not no_future_leak:
        reasons.append("存在未来数据泄漏风险")

    checks["data_integrity"] = data_integrity_ok
    if not data_integrity_ok:
        reasons.append("数据完整性未通过")

    if candidate_result is None or not candidate_result.executable:
        return PromotionVerdict(status="REQUIRES_HUMAN_LABELING", reasons=["候选不可执行，需人工标注"], checks=checks)

    if candidate_result.sample_status == "INSUFFICIENT_SAMPLE":
        reasons.append(f"完整交易数 {candidate_result.sample_count} < {cfg.min_trades}，样本不足")
        return PromotionVerdict(status="INSUFFICIENT_SAMPLE", reasons=reasons, checks=checks)

    checks["min_trades"] = candidate_result.trade_count >= cfg.min_trades
    if not checks["min_trades"]:
        reasons.append(f"交易数 {candidate_result.trade_count} < {cfg.min_trades}")

    # walk-forward 窗口数
    if walk_forward is None or walk_forward.status == "INSUFFICIENT_SAMPLE":
        reasons.append("walk-forward 窗口数不足（< 3）")
        return PromotionVerdict(status="INSUFFICIENT_SAMPLE", reasons=reasons, checks=checks)

    checks["min_windows"] = walk_forward.total_windows >= cfg.min_windows
    if not checks["min_windows"]:
        reasons.append(f"窗口数 {walk_forward.total_windows} < {cfg.min_windows}")

    # 多数窗口不弱于 active
    total = walk_forward.total_windows
    better = walk_forward.windows_candidate_better
    worse = walk_forward.windows_candidate_worse
    checks["majority_better"] = better >= total * cfg.majority_threshold
    if not checks["majority_better"]:
        reasons.append(f"仅 {better}/{total} 窗口优于 active（劣化 {worse}）")

    # 最大回撤不显著恶化
    if active_result and active_result.executable:
        dd_degradation = candidate_result.max_drawdown_pct - active_result.max_drawdown_pct
        checks["drawdown_ok"] = dd_degradation <= cfg.max_drawdown_degradation_pct
        if not checks["drawdown_ok"]:
            reasons.append(f"最大回撤恶化 {dd_degradation:.1f}pp 超过 {cfg.max_drawdown_degradation_pct}pp")
    else:
        checks["drawdown_ok"] = True

    # 不是靠提高仓位增加收益
    cand_pos = candidate_params.get("position_limit_pct", 0.0)
    act_pos = active_params.get("position_limit_pct", 0.0)
    position_increase = cand_pos - act_pos
    checks["not_position_inflated"] = position_increase <= cfg.max_position_increase_pct
    if not checks["not_position_inflated"]:
        reasons.append(f"仓位提升 {position_increase*100:.0f}pp 超过 {cfg.max_position_increase_pct*100:.0f}pp")

    if all(checks.values()):
        return PromotionVerdict(status="APPROVE", reasons=["满足晋级门槛"], checks=checks)
    return PromotionVerdict(status="REJECT", reasons=reasons, checks=checks)
