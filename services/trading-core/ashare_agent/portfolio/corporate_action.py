"""企业行动账户模型：现金分红、红利税(FIFO)、送股转增。

撮合用原始价格，指标用点时间复权价格，账户层单独处理企业行动，避免重复计算。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class Lot:
    """持仓批次（用于 FIFO 计税）。"""
    quantity: int
    buy_date: str
    cost_per_share: float


@dataclass
class CorporateActionEvent:
    symbol: str
    regist_date: str      # 股权登记日
    operate_date: str     # 除权除息日
    pay_date: str         # 派息日
    cash_before_tax: float  # 每股税前现金
    cash_after_tax: float   # 每股税后现金（数据源提供）
    stocks_ps: float        # 每股送股
    reserve_to_stock_ps: float  # 每股转增


def dividend_tax_rate(holding_days: int) -> float:
    """个人投资者股息红利税率。"""
    if holding_days <= 30:
        return 0.20
    if holding_days <= 365:
        return 0.10
    return 0.0


def compute_cash_dividend_before_tax(
    quantity: int,
    cash_before_tax: float,
) -> float:
    """派息日记税前现金分红（全额，不提前扣税）。"""
    return round(quantity * cash_before_tax, 2)


def compute_dividend_tax_on_sale(
    before_tax: float,
    holding_days: int,
) -> Tuple[float, float]:
    """卖出时按 FIFO 批次的实际持股期限扣税。

    持股<=1月 20%，1月~1年 10%，>1年 免税。
    返回 (税, 税后)。
    """
    tax = before_tax * dividend_tax_rate(holding_days)
    after_tax = before_tax - tax
    return round(tax, 2), round(after_tax, 2)


def apply_stock_distribution(
    quantity: int,
    average_cost: float,
    stocks_ps: float,
    reserve_to_stock_ps: float,
) -> Tuple[int, float]:
    """送股/转增：数量按比例增加，成本调整（总价值不变）。"""
    ratio = stocks_ps + reserve_to_stock_ps
    if ratio <= 0:
        return quantity, average_cost
    old_value = quantity * average_cost
    new_quantity = int(quantity * (1 + ratio))
    new_cost = old_value / new_quantity if new_quantity > 0 else average_cost
    return new_quantity, round(new_cost, 6)


class PositionLotTracker:
    """持仓批次追踪（FIFO 计税）。"""

    def __init__(self):
        self.lots: List[Lot] = []

    def add_lot(self, quantity: int, buy_date: str, cost: float):
        self.lots.append(Lot(quantity=quantity, buy_date=buy_date, cost_per_share=cost))

    def total_quantity(self) -> int:
        return sum(l.quantity for l in self.lots)

    def weighted_cost(self) -> float:
        total_qty = self.total_quantity()
        if total_qty == 0:
            return 0.0
        return sum(l.quantity * l.cost_per_share for l in self.lots) / total_qty

    def sell_fifo(self, sell_qty: int, sell_date: str) -> List[Tuple[int, str, float, int]]:
        """FIFO 卖出，返回 (数量, 买入日期, 成本, 持股天数)。"""
        sold: List[Tuple[int, str, float, int]] = []
        remaining = sell_qty
        from datetime import date
        try:
            sell_d = date.fromisoformat(sell_date)
        except ValueError:
            sell_d = None
        while remaining > 0 and self.lots:
            lot = self.lots[0]
            take = min(remaining, lot.quantity)
            if sell_d:
                try:
                    buy_d = date.fromisoformat(lot.buy_date)
                    holding_days = (sell_d - buy_d).days
                except ValueError:
                    holding_days = 0
            else:
                holding_days = 0
            sold.append((take, lot.buy_date, lot.cost_per_share, holding_days))
            lot.quantity -= take
            remaining -= take
            if lot.quantity <= 0:
                self.lots.pop(0)
        return sold
