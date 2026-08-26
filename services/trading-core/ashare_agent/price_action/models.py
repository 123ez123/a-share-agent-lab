"""裸K价格行为系统数据模型。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class KeyLevel(BaseModel):
    """关键位区域（不是精确单价）。"""
    level_id: str
    lower: float
    upper: float
    type: str  # SUPPORT / RESISTANCE
    strength: str  # STRONG / MODERATE / WEAK
    first_seen_dt: str
    last_reaction_dt: str
    reaction_count: int = 0
    role_switched: bool = False
    volume_evidence: bool = False
    evidence: List[str] = Field(default_factory=list)
    confirmed: bool = True
    near_invalidated: bool = False

    @property
    def mid(self) -> float:
        return (self.lower + self.upper) / 2.0


class MarketStructure(BaseModel):
    type: str  # UPTREND / DOWNTREND / RANGE / UNCLEAR
    evidence: List[str] = Field(default_factory=list)


class PriceActionSignal(BaseModel):
    type: str  # BULLISH_PINBAR / FALSE_BREAK / BREAKOUT / RETEST / COMBINATION / BEARISH / NONE
    location_valid: bool = False
    evidence: List[str] = Field(default_factory=list)


class VolumeConfirmation(BaseModel):
    status: str  # CONFIRMED / NEUTRAL / CONFLICTING
    evidence: List[str] = Field(default_factory=list)


class PriceActionAnalysis(BaseModel):
    """一次决策的价格行为分析完整结果。"""
    market_structure: MarketStructure
    support_zones: List[KeyLevel] = Field(default_factory=list)
    resistance_zones: List[KeyLevel] = Field(default_factory=list)
    nearest_support: Optional[KeyLevel] = None
    nearest_resistance: Optional[KeyLevel] = None
    signal: PriceActionSignal
    volume_confirmation: VolumeConfirmation
    # 主 Setup 与辅助证据（同 bar 多信号去重）
    primary_setup: Optional[str] = None
    secondary_evidence: List[str] = Field(default_factory=list)
    entry_plan: Dict[str, Any] = Field(default_factory=lambda: {"mode": "NONE", "price": None})
    stop_plan: Dict[str, Any] = Field(default_factory=lambda: {"price": None, "invalidation_reason": ""})
    target_plan: Dict[str, Any] = Field(default_factory=lambda: {"price": None, "key_level_id": None})
    reward_risk_ratio: Optional[float] = None
    position_pct: float = 0.0
    confidence: int = 0
    action: str = "WATCH"  # WATCH / BUY / HOLD / ADD / REDUCE / SELL / CANCEL
    method_rule_ids: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    provisional_parameters_used: List[str] = Field(default_factory=list)
    # 持仓上下文
    position_context: Dict[str, Any] = Field(default_factory=dict)


class PositionContext(BaseModel):
    """持仓上下文（决策必需）。"""
    state: str = "FLAT"  # FLAT / PENDING_ENTRY / LONG_T1_LOCKED / LONG_AVAILABLE / CLOSED
    quantity: int = 0
    available_quantity: int = 0
    average_cost: Optional[float] = None
    initial_entry_date: Optional[str] = None
    holding_days: int = 0
    unrealized_return: float = 0.0
    max_favorable_excursion: float = 0.0
    max_adverse_excursion: float = 0.0
    entry_setup: Optional[str] = None
    entry_support_zone: Optional[KeyLevel] = None
    entry_invalidation_price: Optional[float] = None
    first_target_zone: Optional[KeyLevel] = None
    add_count: int = 0
