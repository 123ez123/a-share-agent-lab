"""Broker adapter interface and paper trading simulated broker.

日K近似撮合模型：决策在 current_bar 生成，在 next_bar 撮合。
- 限价单按触价规则成交，未触价不成交
- 支持部分成交、撤单、滑点
- T+1、100股整手、佣金/印花税/过户费
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple

from ashare_agent.risk.gate import DeterministicRiskGate
from ashare_agent.schemas.models import (
    Account, ActionType, BarData, Order, OrderStatus, OrderType, Position,
    RiskDecision, Trade, TradeIntent
)


class BrokerAdapter(ABC):
    """Abstract interface for brokers (Paper trading, QMT, etc.)."""

    @abstractmethod
    def get_account(self) -> Account:
        pass

    @abstractmethod
    def get_positions(self) -> Dict[str, Position]:
        pass

    @abstractmethod
    def get_orders(self) -> List[Order]:
        pass

    @abstractmethod
    def get_trades(self) -> List[Trade]:
        pass

    @abstractmethod
    def submit_intent(
        self,
        intent: TradeIntent,
        current_bar: BarData,
        next_bar: Optional[BarData] = None,
        step_index: int = 0,
        episode_id: str = "",
    ) -> Tuple[Optional[Order], RiskDecision]:
        pass


class PaperBrokerAdapter(BrokerAdapter):
    """Simulated Paper Broker matching A-share mechanics on daily bars."""

    def __init__(
        self,
        initial_cash: float = 100000.0,
        risk_gate: Optional[DeterministicRiskGate] = None,
        slippage_bps: float = 2.0,  # 滑点（基点），如 2bp = 0.02%
        participation_rate: float = 1.0,
    ):
        self.risk_gate = risk_gate or DeterministicRiskGate()
        self.slippage_bps = slippage_bps
        self.participation_rate = participation_rate
        self.account = Account(
            initial_cash=initial_cash, cash=initial_cash,
            total_equity=initial_cash, max_equity=initial_cash,
        )
        self.positions: Dict[str, Position] = {}
        self.orders: List[Order] = []
        self.trades: List[Trade] = []
        self.pending_orders: Dict[str, Order] = {}

    def get_account(self) -> Account:
        return self.account

    def get_positions(self) -> Dict[str, Position]:
        return self.positions

    def get_orders(self) -> List[Order]:
        return self.orders

    def get_trades(self) -> List[Trade]:
        return self.trades

    def total_market_value(self) -> float:
        return sum(p.market_value for p in self.positions.values())

    def update_market_price(self, symbol: str, current_bar: BarData):
        pos = self.positions.get(symbol)
        if pos and pos.total_volume > 0:
            pos.current_price = current_bar.close
            pos.market_value = round(pos.total_volume * pos.current_price, 2)
            pos.unrealized_pnl = round(pos.market_value - pos.total_volume * pos.avg_price, 2)
            pos.holding_steps += 1
            if pos.avg_price > 0:
                cur_ret = (pos.current_price - pos.avg_price) / pos.avg_price * 100
                pos.mfe = max(pos.mfe, cur_ret)
                pos.mae = min(pos.mae, cur_ret)

        tot_mv = sum(p.market_value for p in self.positions.values())
        self.account.market_value = round(tot_mv, 2)
        self.account.total_equity = round(self.account.cash + tot_mv, 2)
        self.account.pnl = round(self.account.total_equity - self.account.initial_cash, 2)
        self.account.pnl_ratio = round((self.account.total_equity - self.account.initial_cash) / self.account.initial_cash * 100, 2)
        if self.account.total_equity > self.account.max_equity:
            self.account.max_equity = self.account.total_equity
        if self.account.max_equity > 0:
            dd = (self.account.max_equity - self.account.total_equity) / self.account.max_equity
            self.account.max_drawdown = max(self.account.max_drawdown, round(dd, 4))

    def settle_t_plus_1(self):
        for pos in self.positions.values():
            pos.available_volume = pos.total_volume

    def _match_price(self, intent: TradeIntent, next_bar: BarData) -> Tuple[bool, float]:
        """按限价触价规则判断是否成交，返回 (成交?, 成交价)。"""
        slippage = next_bar.open * (self.slippage_bps / 10000.0)
        if intent.order_type == OrderType.MARKET:
            # 市价单按开盘价 + 滑点
            if intent.action == ActionType.BUY:
                return True, round(next_bar.open + slippage, 4)
            return True, round(next_bar.open - slippage, 4)

        limit = intent.limit_price or next_bar.open
        if intent.action == ActionType.BUY:
            if next_bar.low <= limit:  # 触及限价
                fill = min(limit, next_bar.open) + slippage
                return True, round(fill, 4)
            return False, 0.0
        else:  # SELL
            if next_bar.high >= limit:
                fill = max(limit, next_bar.open) - slippage
                return True, round(fill, 4)
            return False, 0.0

    def submit_intent(
        self,
        intent: TradeIntent,
        current_bar: BarData,
        next_bar: Optional[BarData] = None,
        step_index: int = 0,
        episode_id: str = "",
    ) -> Tuple[Optional[Order], RiskDecision]:
        symbol = current_bar.symbol
        pos = self.positions.setdefault(symbol, Position(symbol=symbol))

        exec_price_hint = next_bar.open if next_bar is not None else current_bar.close
        risk_decision = self.risk_gate.validate_intent(
            intent=intent, account=self.account, position=pos,
            current_bar=current_bar, next_bar_open=exec_price_hint,
            total_position_market_value=self.total_market_value(),
            episode_id=episode_id,
        )

        if not risk_decision.passed or intent.action in (ActionType.HOLD, ActionType.WAIT):
            return None, risk_decision

        volume_to_trade = risk_decision.adjusted_volume
        if volume_to_trade <= 0:
            return None, risk_decision

        # 无下一根 K 线时无法撮合（避免用当日收盘价成交）
        if next_bar is None:
            return None, RiskDecision(passed=False, reason="[RK10] 无下一根K线，无法撮合", rule_ids=["RK10"])

        order_id = f"ord_{uuid.uuid4().hex[:8]}"
        order = Order(
            order_id=order_id, episode_id=episode_id, symbol=symbol,
            action=intent.action, order_type=intent.order_type,
            price=intent.limit_price or next_bar.open, volume=volume_to_trade,
            status=OrderStatus.SUBMITTING, created_at_step=step_index,
            remaining_volume=volume_to_trade,
        )
        self.orders.append(order)

        matched, fill_price = self._match_price(intent, next_bar)
        if not matched:
            # 限价未触及 → 挂单状态（可撤单），非直接过期
            order.status = OrderStatus.ACCEPTED
            order.reject_reason = "限价未触及，挂单中"
            return order, RiskDecision(passed=True, reason="限价未触及，挂单中", rule_ids=risk_decision.rule_ids, adjusted_volume=0)

        # 部分成交（按参与率）
        fill_volume = max(100, int(volume_to_trade * self.participation_rate) // 100 * 100) if self.participation_rate < 1.0 else volume_to_trade
        fill_volume = min(fill_volume, volume_to_trade)
        self._execute_fill(order, current_bar, fill_price, fill_volume, step_index, episode_id)
        return order, risk_decision

    def _execute_fill(
        self, order: Order, current_bar: BarData, fill_price: float,
        fill_volume: int, step_index: int, episode_id: str,
    ):
        symbol = order.symbol
        pos = self.positions[symbol]
        trade_amount = round(fill_volume * fill_price, 2)

        raw_comm = trade_amount * self.risk_gate.commission_rate
        commission = max(raw_comm, self.risk_gate.min_commission)
        transfer_fee = round(trade_amount * self.risk_gate.transfer_fee, 2)
        stamp_duty = round(trade_amount * self.risk_gate.stamp_duty, 2) if order.action == ActionType.SELL else 0.0
        total_fee = round(commission + transfer_fee + stamp_duty, 2)

        if order.action == ActionType.BUY:
            total_deduction = trade_amount + total_fee
            if self.account.cash < total_deduction:
                order.status = OrderStatus.REJECTED
                order.reject_reason = "成交时可用现金不足"
                return
            self.account.cash = round(self.account.cash - total_deduction, 2)
            self.account.total_fee = round(self.account.total_fee + total_fee, 2)
            new_tot_vol = pos.total_volume + fill_volume
            new_cost = pos.total_volume * pos.avg_price + trade_amount
            pos.avg_price = round(new_cost / new_tot_vol, 2) if new_tot_vol > 0 else 0.0
            pos.total_volume = new_tot_vol
        elif order.action == ActionType.SELL:
            realized = (fill_price - pos.avg_price) * fill_volume - total_fee
            pos.realized_pnl = round(pos.realized_pnl + realized, 2)
            pos.total_volume = max(0, pos.total_volume - fill_volume)
            pos.available_volume = max(0, pos.available_volume - fill_volume)
            self.account.cash = round(self.account.cash + (trade_amount - total_fee), 2)
            self.account.total_fee = round(self.account.total_fee + total_fee, 2)
            if pos.total_volume == 0:
                pos.avg_price = 0.0
                pos.mfe = 0.0
                pos.mae = 0.0

        order.status = OrderStatus.FILLED if fill_volume == order.volume else OrderStatus.PARTIALLY_FILLED
        order.filled_volume = fill_volume
        order.filled_amount = trade_amount
        order.avg_fill_price = fill_price
        order.remaining_volume = order.volume - fill_volume
        order.fee = total_fee

        trade = Trade(
            trade_id=f"trd_{uuid.uuid4().hex[:8]}", order_id=order.order_id,
            episode_id=episode_id, symbol=symbol, action=order.action,
            price=fill_price, volume=fill_volume, amount=trade_amount, fee=total_fee,
            step_index=step_index, timestamp=current_bar.dt,
        )
        self.trades.append(trade)
        self.update_market_price(symbol, current_bar)

    def cancel_order(self, order_id: str) -> Optional[Order]:
        """撤单：仅未完全成交的订单可撤。"""
        for o in self.orders:
            if o.order_id == order_id:
                if o.status in (OrderStatus.SUBMITTING, OrderStatus.SUBMITTED, OrderStatus.ACCEPTED, OrderStatus.PARTIALLY_FILLED):
                    o.status = OrderStatus.CANCELLED
                    return o
        return None


class QmtBrokerAdapter(BrokerAdapter):
    """Reserved QMT Broker Adapter. Strictly disabled in Phase 1."""

    def __init__(self, enable_live: bool = False):
        self.enable_live = enable_live

    def get_account(self) -> Account:
        raise NotImplementedError("QMT adapter is reserved and disabled in Phase 1.")

    def get_positions(self) -> Dict[str, Position]:
        raise NotImplementedError("QMT adapter is reserved and disabled in Phase 1.")

    def get_orders(self) -> List[Order]:
        raise NotImplementedError("QMT adapter is reserved and disabled in Phase 1.")

    def get_trades(self) -> List[Trade]:
        raise NotImplementedError("QMT adapter is reserved and disabled in Phase 1.")

    def submit_intent(
        self, intent: TradeIntent, current_bar: BarData, next_bar: Optional[BarData] = None,
        step_index: int = 0, episode_id: str = "",
    ) -> Tuple[Optional[Order], RiskDecision]:
        raise PermissionError("QMT real order routing is strictly disabled in current phase.")
