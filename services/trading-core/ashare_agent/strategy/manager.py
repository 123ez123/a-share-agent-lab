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
    status: str = "CANDIDATE"  # ACTIVE, CANDIDATE, REJECTED, ARCHIVED
    created_at: str
    updated_at: str
    author: str = "Agent-Learner"
    validation_metrics: Optional[Dict[str, Any]] = None
    # 验证可信状态：VALID / INSUFFICIENT_SAMPLE / REQUIRES_HUMAN_LABELING / INVALIDATED_*
    validation_status: Optional[str] = None
    validation_note: Optional[str] = None
    is_active: bool = False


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

    def approve_version(self, version_id: str) -> StrategyVersion:
        """用户明确批准候选版本成为 active。"""
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")

        for v in self.versions.values():
            v.is_active = False
            if v.status == "ACTIVE":
                v.status = "ARCHIVED"

        target.status = "ACTIVE"
        target.is_active = True
        target.updated_at = datetime.now().isoformat()
        self._save()
        return target

    def reject_version(self, version_id: str, reason: str = "") -> StrategyVersion:
        target = self.versions.get(version_id)
        if not target:
            raise ValueError(f"Version {version_id} not found.")

        target.status = "REJECTED"
        target.description += f" [已拒绝: {reason}]"
        target.updated_at = datetime.now().isoformat()
        self._save()
        return target
