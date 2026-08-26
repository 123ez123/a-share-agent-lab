"""Strategy version management, candidate validation, and out-of-sample backtesting.

- 版本管理 + 用户批准门（active 只经 approve 切换）
- 候选策略验证：可执行规则跑真实回测，纯文本规则标记 REQUIRES_HUMAN_LABELING
- 不再使用任何硬编码收益/Sharpe 作为业务结果
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from ashare_agent.strategy.backtest import (
    BacktestResult, extract_executable_params, run_backtest,
)
from ashare_agent.schemas.models import BarData


class StrategyVersion(BaseModel):
    version_id: str
    parent_version_id: Optional[str] = None
    version_tag: str
    name: str
    description: str
    rules: Dict[str, Any]
    status: str = "CANDIDATE"  # 兼容旧字段
    created_at: str
    updated_at: str
    author: str = "Agent-Learner"
    validation_metrics: Optional[Dict[str, Any]] = None
    # 验证可信状态：VALID / INSUFFICIENT_SAMPLE / REQUIRES_HUMAN_LABELING / INVALIDATED_*
    validation_status: Optional[str] = None
    validation_note: Optional[str] = None
    is_active: bool = False
    # 候选策略生命周期状态机
    lifecycle_status: str = "DRAFT"


# 生命周期状态机允许的跳转
LIFECYCLE_TRANSITIONS = {
    "DRAFT": {"PENDING_USER_APPROVAL", "REJECTED"},
    "PENDING_USER_APPROVAL": {"USER_APPROVED_PENDING_VALIDATION", "REJECTED"},
    "USER_APPROVED_PENDING_VALIDATION": {"VALIDATION_RUNNING", "REJECTED"},
    "VALIDATION_RUNNING": {"VALIDATED", "VALIDATION_FAILED"},
    "VALIDATION_FAILED": {"USER_APPROVED_PENDING_VALIDATION", "REJECTED"},
    "VALIDATED": {"READY_FOR_ACTIVATION", "REJECTED"},
    "READY_FOR_ACTIVATION": {"ACTIVE_FOR_TRAINING", "REJECTED"},
    "ACTIVE_FOR_TRAINING": {"ARCHIVED"},
    "ARCHIVED": set(),
    "REJECTED": set(),
}


class ValidationReport(BaseModel):
    version_tag: str
    executable: bool
    status: str  # OK / REQUIRES_HUMAN_LABELING / NO_DATA / ERROR
    total_return_pct: float = 0.0
    benchmark_return_pct: float = 0.0
    excess_return_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe: Optional[float] = None
    sortino: Optional[float] = None
    calmar: Optional[float] = None
    win_rate_pct: float = 0.0
    profit_loss_ratio: Optional[float] = None
    profit_factor: Optional[float] = None
    trade_count: int = 0
    total_fee: float = 0.0
    recommendation: str = "REQUIRES_HUMAN_LABELING"
    explanation: str = ""


class StrategyVersionManager:
    """Manages active strategies and candidate iterations safely without automatic overwriting."""

    def __init__(self, storage_path: str = "data/strategy_versions.json"):
        self.storage_path = storage_path
        os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
        self.versions: Dict[str, StrategyVersion] = {}
        self._load()
        if not self.versions:
            self._init_baseline()

    def _init_baseline(self):
        v1 = StrategyVersion(
            version_id="strat_v1_0",
            version_tag="V1.0",
            name="DEMO_BASELINE_STRATEGY",
            description="演示基线策略（不代表用户真实交易方法，未配置规则标记为UNCONFIGURED）",
            rules={
                "MR01": {"name": "顺势原则", "enabled": True, "condition": "UNCONFIGURED"},
                "EN01": {"name": "低吸突破", "enabled": True, "condition": "UNCONFIGURED", "position_limit_pct": 0.30},
                "EX01": {"name": "硬性止损", "enabled": True, "stop_loss_pct": 0.07},
                "EX02": {"name": "移动止盈", "enabled": True, "take_profit_pct": 0.15},
                "PS01": {"name": "仓位上限", "enabled": True, "position_limit_pct": 0.30},
                "RK01": {"name": "T+1铁律", "enabled": True},
            },
            status="ACTIVE",
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            is_active=True,
            validation_metrics=None,  # 未验证，不造假指标
        )
        self.versions[v1.version_id] = v1
        self._save()

    def _load(self):
        if os.path.exists(self.storage_path):
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for k, v in data.items():
                        self.versions[k] = StrategyVersion(**v)
            except Exception:
                pass

    def _save(self):
        with open(self.storage_path, "w", encoding="utf-8") as f:
            data = {k: v.model_dump() for k, v in self.versions.items()}
            json.dump(data, f, ensure_ascii=False, indent=2)

    def init_price_action_v0_1(self) -> StrategyVersion:
        """创建裸K价格行为交易系统 V0.1 作为训练用 active，DEMO_BASELINE 降级为仅供测试。"""
        from ashare_agent.strategy.price_action_rules import build_price_action_v0_1_rules

        # DEMO 基线降级
        for v in self.versions.values():
            if v.name == "DEMO_BASELINE_STRATEGY" and v.is_active:
                v.is_active = False
                v.status = "ARCHIVED"

        # 若已存在 PRICE_ACTION_V0_1 则直接激活
        for v in self.versions.values():
            if v.name == "PRICE_ACTION_V0_1":
                v.is_active = True
                v.status = "ACTIVE"
                v.updated_at = datetime.now().isoformat()
                self._save()
                return v

        rules = build_price_action_v0_1_rules()
        v01 = StrategyVersion(
            version_id="strat_price_action_v0_1",
            version_tag="V0.1-PA",
            name="PRICE_ACTION_V0_1",
            description="A股裸K价格行为交易系统 V0.1（基于公开价格行为框架，结合用户交易习惯）",
            rules=rules,
            status="ACTIVE",
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            is_active=True,
            validation_metrics=None,
            validation_status="ACTIVE_FOR_TRAINING",
            validation_note="可用于历史训练，尚未证明可盈利，禁止真实交易",
            lifecycle_status="ACTIVE_FOR_TRAINING",
        )
        self.versions[v01.version_id] = v01
        self._save()
        return v01

    def get_active_strategy(self) -> StrategyVersion:
        for v in self.versions.values():
            if v.is_active:
                return v
        return list(self.versions.values())[0]

    def list_versions(self) -> List[StrategyVersion]:
        return list(self.versions.values())

    def create_candidate(
        self,
        name: str,
        description: str,
        rules: Dict[str, Any],
        parent_version_tag: Optional[str] = None,
    ) -> StrategyVersion:
        parent = parent_version_tag or self.get_active_strategy().version_tag
        candidate_count = len(self.versions)
        cand_tag = f"V1.{candidate_count}"
        cand_id = f"strat_{uuid.uuid4().hex[:8]}"

        cand = StrategyVersion(
            version_id=cand_id,
            version_tag=cand_tag,
            parent_version_id=parent,
            name=name,
            description=description,
            rules=rules,
            status="CANDIDATE",
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            is_active=False,
            lifecycle_status="PENDING_USER_APPROVAL",
        )
        self.versions[cand_id] = cand
        self._save()
        return cand

    def validate_candidate(self, version_id: str, bars: List[BarData]) -> ValidationReport:
        """对候选策略运行真实回测（可执行规则），纯文本规则标记 REQUIRES_HUMAN_LABELING。"""
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")

        params = extract_executable_params(target.rules)
        if params is None:
            report = ValidationReport(
                version_tag=target.version_tag,
                executable=False,
                status="REQUIRES_HUMAN_LABELING",
                recommendation="REQUIRES_HUMAN_LABELING",
                explanation="该候选为纯文本规则，尚未转换为可执行逻辑，需人工标注后验证，不能显示虚假收益。",
            )
            target.validation_metrics = report.model_dump()
            target.updated_at = datetime.now().isoformat()
            self._save()
            return report

        result = run_backtest(bars, params)
        if not result.executable:
            report = ValidationReport(
                version_tag=target.version_tag, executable=False, status=result.status,
                recommendation="REQUIRES_HUMAN_LABELING", explanation=result.reason,
            )
        else:
            rec = "APPROVE" if (result.excess_return_pct > 0 and (result.sharpe or 0) > 0) else "REVISE"
            report = ValidationReport(
                version_tag=target.version_tag, executable=True, status="OK",
                total_return_pct=result.total_return_pct,
                benchmark_return_pct=result.benchmark_return_pct,
                excess_return_pct=result.excess_return_pct,
                max_drawdown_pct=result.max_drawdown_pct,
                sharpe=result.sharpe, sortino=result.sortino, calmar=result.calmar,
                win_rate_pct=result.win_rate_pct,
                profit_loss_ratio=result.profit_loss_ratio, profit_factor=result.profit_factor,
                trade_count=result.trade_count, total_fee=result.total_fee,
                recommendation=rec,
                explanation="真实回测结果（由 orders/fills/equity curve 计算）",
            )

        target.validation_metrics = report.model_dump()
        target.updated_at = datetime.now().isoformat()
        self._save()
        return report

    def validate_active(self, bars: List[BarData]) -> ValidationReport:
        """对当前 active 版本运行相同条件的回测，用于对比。"""
        active = self.get_active_strategy()
        return self._validate_version(active, bars)

    def _validate_version(self, target: StrategyVersion, bars: List[BarData]) -> ValidationReport:
        params = extract_executable_params(target.rules)
        if params is None:
            return ValidationReport(
                version_tag=target.version_tag, executable=False, status="REQUIRES_HUMAN_LABELING",
                recommendation="REQUIRES_HUMAN_LABELING", explanation="纯文本规则，需人工标注",
            )
        result = run_backtest(bars, params)
        rec = "APPROVE" if (result.excess_return_pct > 0 and (result.sharpe or 0) > 0) else "REVISE"
        return ValidationReport(
            version_tag=target.version_tag, executable=True, status="OK",
            total_return_pct=result.total_return_pct,
            benchmark_return_pct=result.benchmark_return_pct,
            excess_return_pct=result.excess_return_pct,
            max_drawdown_pct=result.max_drawdown_pct,
            sharpe=result.sharpe, sortino=result.sortino, calmar=result.calmar,
            win_rate_pct=result.win_rate_pct,
            profit_loss_ratio=result.profit_loss_ratio, profit_factor=result.profit_factor,
            trade_count=result.trade_count, total_fee=result.total_fee,
            recommendation=rec, explanation="真实回测结果",
        )

    def invalidate_validations(self, reason: str = "存在qfq复权未来泄漏风险，且交易样本不足"):
        """将所有已有验证结果的版本标记为失效，禁止其收益用于「迭代有效」结论。"""
        status = "INVALIDATED_PENDING_POINT_IN_TIME_ADJUSTMENT"
        for v in self.versions.values():
            if v.validation_metrics is not None or v.validation_status is None:
                v.validation_status = status
                v.validation_note = reason
                v.updated_at = datetime.now().isoformat()
        self._save()

    def _transition(self, version_id: str, target_status: str, note: str = "") -> StrategyVersion:
        """状态机跳转：校验合法性，非法跳转抛 ValueError（后端 409）。"""
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")
        allowed = LIFECYCLE_TRANSITIONS.get(target.lifecycle_status, set())
        if target_status not in allowed:
            raise ValueError(
                f"非法状态跳转: {target.lifecycle_status} -> {target_status}，当前仅允许 {sorted(allowed)}"
            )
        target.lifecycle_status = target_status
        target.updated_at = datetime.now().isoformat()
        if note:
            target.description += f" [{note}]"
        self._save()
        return target

    def approve_version(self, version_id: str) -> StrategyVersion:
        """第一次批准：只进入 USER_APPROVED_PENDING_VALIDATION，绝不修改 active。"""
        return self._transition(version_id, "USER_APPROVED_PENDING_VALIDATION", "用户首次批准，待验证")

    def start_validation(self, version_id: str) -> StrategyVersion:
        """开始验证。"""
        return self._transition(version_id, "VALIDATION_RUNNING", "验证中")

    def complete_validation(self, version_id: str, passed: bool) -> StrategyVersion:
        """验证完成。"""
        return self._transition(version_id, "VALIDATED" if passed else "VALIDATION_FAILED",
                                "验证通过" if passed else "验证失败")

    def mark_ready_for_activation(self, version_id: str) -> StrategyVersion:
        """满足晋级门槛，标记可激活。"""
        return self._transition(version_id, "READY_FOR_ACTIVATION", "满足晋级门槛")

    def activate_for_training(self, version_id: str) -> StrategyVersion:
        """第二次明确激活：新版本 ACTIVE_FOR_TRAINING，旧 active 进入 ARCHIVED。"""
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")
        # 必须已通过验证且标记可激活
        if target.lifecycle_status not in ("VALIDATED", "READY_FOR_ACTIVATION"):
            raise ValueError(f"版本未验证通过，不能激活（当前 {target.lifecycle_status}）")

        # 旧 active 归档
        for v in self.versions.values():
            if v.is_active and v.version_id != version_id:
                v.is_active = False
                v.lifecycle_status = "ARCHIVED"
                v.status = "ARCHIVED"

        target.is_active = True
        target.status = "ACTIVE"
        target.lifecycle_status = "ACTIVE_FOR_TRAINING"
        target.validation_status = "ACTIVE_FOR_TRAINING"
        target.validation_note = "NOT_VALIDATED_FOR_LIVE_TRADING"
        target.updated_at = datetime.now().isoformat()
        self._save()
        return target

    def reject_version(self, version_id: str, reason: str = "") -> StrategyVersion:
        """拒绝候选：进入 REJECTED 终态，保留历史记录，不删除。"""
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")
        target.lifecycle_status = "REJECTED"
        target.status = "REJECTED"
        target.description += f" [已拒绝: {reason}]"
        target.updated_at = datetime.now().isoformat()
        self._save()
        return target
