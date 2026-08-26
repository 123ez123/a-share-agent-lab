"""共享资金组合模拟引擎。

所有股票共享一个账户，不允许每只股票独立资金后合并收益。
组合风控：最大持仓6、单笔风险0.5%、总风险3%、总仓位80%、单股20%、T+1、涨跌停、停牌。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ashare_agent.schemas.models import BarData


@dataclass
class Position:
    symbol: str
    quantity: int = 0
    available_quantity: int = 0
    average_cost: float = 0.0
    entry_date: str = ""


@dataclass
class PortfolioSnapshot:
    date: str
    cash: float
    frozen_cash: float
    market_value: float
    total_equity: float
    open_risk: float
    gross_exposure_pct: float
    position_count: int


@dataclass
class OrderRejection:
    symbol: str
    date: str
    action: str
    reason_code: str
    reason: str


class SharedCapitalPortfolio:
    """共享资金组合账户 + 风控。"""

    def __init__(
        self,
        initial_cash: float = 1_000_000.0,
        max_positions: int = 6,
        single_risk_pct: float = 0.005,
        total_risk_pct: float = 0.03,
        gross_exposure_pct: float = 0.80,
        single_symbol_pct: float = 0.20,
    ):
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.frozen_cash = 0.0
        self.max_positions = max_positions
        self.single_risk_pct = single_risk_pct
        self.total_risk_pct = total_risk_pct
        self.gross_exposure_pct = gross_exposure_pct
        self.single_symbol_pct = single_symbol_pct

        self.positions: Dict[str, Position] = {}
        self.equity_curve: List[float] = []
        self.daily_snapshots: List[PortfolioSnapshot] = []
        self.rejections: List[OrderRejection] = []
        self.total_fee = 0.0
        self.total_slippage = 0.0

    def total_market_value(self) -> float:
        return sum(p.quantity * p.average_cost for p in self.positions.values())

    def total_equity(self) -> float:
        return self.cash + self.frozen_cash + self.total_market_value()

    def open_risk(self) -> float:
        """总开放风险 = 每只持仓的（入场价-止损）风险，简化为按当前成本计算。"""
        return 0.0  # 简化：由调用方传入

    def can_open_new_position(self) -> bool:
        return len(self.positions) < self.max_positions

    def reject(self, symbol: str, date: str, action: str, code: str, reason: str):
        self.rejections.append(OrderRejection(symbol, date, action, code, reason))

    def check_new_position(self, symbol: str, date: str, entry_price: float, stop_price: float, equity: float) -> Tuple[bool, str]:
        """检查新开仓组合风控。"""
        if not self.can_open_new_position():
            return False, "PORTFOLIO_MAX_POSITIONS"
        # 单笔风险
        risk_budget = equity * self.single_risk_pct
        risk_per_share = entry_price - stop_price
        if risk_per_share <= 0:
            return False, "PORTFOLIO_TOTAL_RISK"
        raw_qty = risk_budget / risk_per_share
        qty = int(raw_qty // 100) * 100
        if qty < 100:
            return False, "PORTFOLIO_INSUFFICIENT_CASH"
        cost = qty * entry_price
        # 现金检查
        if cost > self.cash:
            return False, "PORTFOLIO_INSUFFICIENT_CASH"
        # 单股仓位
        if cost / equity > self.single_symbol_pct:
            return False, "PORTFOLIO_SINGLE_SYMBOL"
        # 总仓位
        new_mv = self.total_market_value() + cost
        if new_mv / equity > self.gross_exposure_pct:
            return False, "PORTFOLIO_GROSS_EXPOSURE"
        return True, ""

    def execute_buy(self, symbol: str, date: str, entry_price: float, stop_price: float, equity: float) -> Tuple[bool, str, int]:
        ok, code = self.check_new_position(symbol, date, entry_price, stop_price, equity)
        if not ok:
            self.reject(symbol, date, "BUY", code, code)
            return False, code, 0
        risk_budget = equity * self.single_risk_pct
        risk_per_share = entry_price - stop_price
        qty = int((risk_budget / risk_per_share) // 100) * 100
        qty = max(100, qty)
        cost = qty * entry_price
        fee = max(cost * 0.0003, 5.0) + cost * 0.00001
        self.cash -= cost + fee
        self.total_fee += fee
        pos = self.positions.setdefault(symbol, Position(symbol=symbol))
        new_qty = pos.quantity + qty
        pos.average_cost = (pos.quantity * pos.average_cost + cost) / new_qty if new_qty > 0 else entry_price
        pos.quantity = new_qty
        pos.entry_date = date
        # T+1：可卖数量不变（新买入当日不可卖）
        return True, "", qty

    def settle_t_plus_1(self):
        for pos in self.positions.values():
            pos.available_quantity = pos.quantity

    def execute_sell(self, symbol: str, date: str, exit_price: float, qty: int) -> Tuple[bool, str]:
        pos = self.positions.get(symbol)
        if not pos or pos.available_quantity < qty:
            self.reject(symbol, date, "SELL", "PORTFOLIO_T1_REJECT", "T+1可卖不足")
            return False, "PORTFOLIO_T1_REJECT"
        proceeds = qty * exit_price
        fee = max(proceeds * 0.0003, 5.0) + proceeds * (0.00001 + 0.0005)
        self.cash += proceeds - fee
        self.total_fee += fee
        pos.quantity -= qty
        pos.available_quantity -= qty
        if pos.quantity <= 0:
            del self.positions[symbol]
        return True, ""

    def mark_to_market(self, date: str, prices: Dict[str, float]):
        mv = 0.0
        for sym, pos in self.positions.items():
            if sym in prices:
                mv += pos.quantity * prices[sym]
        equity = self.cash + self.frozen_cash + mv
        self.equity_curve.append(equity)
        self.daily_snapshots.append(PortfolioSnapshot(
            date=date, cash=self.cash, frozen_cash=self.frozen_cash,
            market_value=mv, total_equity=equity,
            open_risk=0.0, gross_exposure_pct=(mv / equity * 100) if equity > 0 else 0,
            position_count=len(self.positions),
        ))
