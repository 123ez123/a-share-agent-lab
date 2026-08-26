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
    entry_plan: Dict[str, Any] = Field(default_factory=lambda: {"mode": "NONE", "price": None})
    stop_plan: Dict[str, Any] = Field(default_factory=lambda: {"price": None, "invalidation_reason": ""})
    target_plan: Dict[str, Any] = Field(default_factory=lambda: {"price": None, "key_level_id": None})
    reward_risk_ratio: Optional[float] = None
    position_pct: float = 0.0
    confidence: int = 0
    action: str = "WATCH"  # BUY / SELL / HOLD / WATCH
    method_rule_ids: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    provisional_parameters_used: List[str] = Field(default_factory=list)
