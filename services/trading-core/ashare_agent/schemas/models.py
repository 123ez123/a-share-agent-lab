"""Data models and schemas for A-share agent lab."""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


class MarketRegime(str, Enum):
    BULL = "BULL"
    BEAR = "BEAR"
    OSCILLATING = "OSCILLATING"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"


class ActionType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    WAIT = "WAIT"


class DataSource(str, Enum):
    BAOSTOCK = "BAOSTOCK"
    TUSHARE = "TUSHARE"
    QMT = "QMT"
    MOCK = "MOCK"
    FIXTURE = "FIXTURE"


# 正式训练默认只允许以下数据源
PRODUCTION_SOURCES = {DataSource.BAOSTOCK, DataSource.TUSHARE, DataSource.QMT}


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    SUBMITTING = "SUBMITTING"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class AgentState(str, Enum):
    IDLE = "IDLE"
    LOADING_DATA = "LOADING_DATA"
    REPLAYING = "REPLAYING"
    TECHNICAL_ANALYSIS = "TECHNICAL_ANALYSIS"
    GENERATING_INTENT = "GENERATING_INTENT"
    RISK_REVIEW = "RISK_REVIEW"
    RISK_REJECTED = "RISK_REJECTED"
    ORDER_SIMULATING = "ORDER_SIMULATING"
    ORDER_FILLED = "ORDER_FILLED"
    ORDER_UNFILLED = "ORDER_UNFILLED"
    POSITION_MONITORING = "POSITION_MONITORING"
    REFLECTING = "REFLECTING"
    PROPOSING_ITERATION = "PROPOSING_ITERATION"
    VALIDATING_CANDIDATE = "VALIDATING_CANDIDATE"
    ITERATION_ACCEPTED = "ITERATION_ACCEPTED"
    ITERATION_REJECTED = "ITERATION_REJECTED"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    ERROR = "ERROR"


class BarData(BaseModel):
    symbol: str
    dt: str  # YYYY-MM-DD
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    adjust_factor: float = 1.0
    turnover_rate: Optional[float] = None
    is_st: bool = False
    is_suspended: bool = False
    limit_up: Optional[float] = None
    limit_down: Optional[float] = None
    source: DataSource = DataSource.BAOSTOCK


class MaskedBarData(BaseModel):
    step_index: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    ma5: Optional[float] = None
    ma10: Optional[float] = None
    ma20: Optional[float] = None
    ma60: Optional[float] = None
    vol_ma5: Optional[float] = None
    vol_ma10: Optional[float] = None
    pct_chg: float = 0.0
    amplitude: float = 0.0
    turnover_rate: Optional[float] = None
    dist_high_20: float = 0.0
    dist_low_20: float = 0.0
    consecutive_up: int = 0
    consecutive_down: int = 0
    is_suspended: bool = False
    is_limit_up: bool = False
    is_limit_down: bool = False


class TradeIntent(BaseModel):
    action: ActionType
    symbol: str = "MASKED"
    position_pct: float = Field(default=0.0, ge=0.0, le=1.0)
    order_type: OrderType = OrderType.LIMIT
    limit_price: Optional[float] = Field(default=None, gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    confidence: int = Field(default=50, ge=0, le=100)
    reason: List[str] = Field(default_factory=list)
    method_rule_ids: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_trade_conditions(self):
        # BUY/SELL 必须有 reason 与 rule_ids
        if self.action in (ActionType.BUY, ActionType.SELL):
            if not self.reason:
                raise ValueError("BUY/SELL 必须提供 reason")
            if not self.method_rule_ids:
                raise ValueError("BUY/SELL 必须提供 method_rule_ids")
            if self.action == ActionType.BUY and self.position_pct <= 0:
                raise ValueError("BUY 的 position_pct 必须大于 0")
        # LIMIT 必须提供 limit_price
        if self.order_type == OrderType.LIMIT and self.action in (ActionType.BUY, ActionType.SELL):
            if self.limit_price is None:
                raise ValueError("LIMIT 订单必须提供 limit_price")
        # 拒绝 quantity 与 position_pct 冲突的未知危险字段
        extra = getattr(self, "__pydantic_extra__", None)
        if extra and "quantity" in extra:
            raise ValueError("不允许 quantity 与 position_pct 同时指定")
        return self

    model_config = {"extra": "forbid"}


class RiskDecision(BaseModel):
    passed: bool
    reason: str = ""
    rule_ids: List[str] = Field(default_factory=list)
    adjusted_volume: int = 0
    estimated_cost: float = 0.0


class Order(BaseModel):
    order_id: str
    episode_id: str
    symbol: str
    action: ActionType
    order_type: OrderType
    price: float
    volume: int
    status: OrderStatus
    created_at_step: int
    filled_volume: int = 0
    filled_amount: float = 0.0
    avg_fill_price: float = 0.0
    remaining_volume: int = 0
    fee: float = 0.0
    reject_reason: Optional[str] = None


class Trade(BaseModel):
    trade_id: str
    order_id: str
    episode_id: str
    symbol: str
    action: ActionType
    price: float
    volume: int
    amount: float
    fee: float
    step_index: int
    timestamp: str


class Position(BaseModel):
    symbol: str
    total_volume: int = 0
    available_volume: int = 0
    avg_price: float = 0.0
    current_price: float = 0.0
    market_value: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    holding_steps: int = 0
    mfe: float = 0.0  # Max favorable excursion (%)
    mae: float = 0.0  # Max adverse excursion (%)


class Account(BaseModel):
    initial_cash: float = 100000.0
    cash: float = 100000.0
    frozen_cash: float = 0.0
    market_value: float = 0.0
    total_equity: float = 100000.0
    total_fee: float = 0.0
    pnl: float = 0.0
    pnl_ratio: float = 0.0
    max_equity: float = 100000.0
    max_drawdown: float = 0.0


class TrainingEvent(BaseModel):
    event_id: str
    sequence: int
    timestamp: str
    episode_id: str
    agent: str
    state: AgentState
    message: str
    rule_ids: List[str] = Field(default_factory=list)
    strategy_version: str = "V1.0"
    metrics: Dict[str, Any] = Field(default_factory=dict)
    severity: str = "info"  # info, warning, error, success


class EpisodeSummary(BaseModel):
    episode_id: str
    symbol: str
    symbol_name: str
    start_date: str
    end_date: str
    total_steps: int
    human_trades_count: int
    agent_trades_count: int
    human_return_pct: float
    agent_return_pct: float
    benchmark_return_pct: float
    max_drawdown: float
    rule_compliance_pct: float
    ai_human_alignment_pct: float
    risk_reject_count: int
    created_at: str
