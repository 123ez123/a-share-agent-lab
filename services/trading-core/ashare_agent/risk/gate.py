"""Deterministic Hard Risk Gate: strictly enforces Chinese A-share trading and risk management rules."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

from ashare_agent.schemas.models import (
    Account, ActionType, BarData, Position, RiskDecision, TradeIntent
)


class DeterministicRiskGate:
    """
    Code-based deterministic risk gate with ultimate veto power.
    No LLM hallucinations can bypass these constraints.
    """

    def __init__(
        self,
        max_single_position_pct: float = 0.50,
        max_total_position_pct: float = 0.95,
        max_drawdown_limit: float = 0.20,
        max_daily_loss_pct: float = 0.05,
        commission_rate: float = 0.0003,
        min_commission: float = 5.0,
        stamp_duty: float = 0.0005,
        transfer_fee: float = 0.00001,
        slippage_ticks: int = 1,
        max_orders_per_bar: int = 3,
        max_orders_per_episode: int = 200,
    ):
        self.max_single_position_pct = max_single_position_pct
        self.max_total_position_pct = max_total_position_pct
        self.max_drawdown_limit = max_drawdown_limit
        self.max_daily_loss_pct = max_daily_loss_pct
        self.commission_rate = commission_rate
        self.min_commission = min_commission
        self.stamp_duty = stamp_duty
        self.transfer_fee = transfer_fee
        self.slippage_ticks = slippage_ticks
        self.max_orders_per_bar = max_orders_per_bar
        self.max_orders_per_episode = max_orders_per_episode

        self.is_emergency_stopped = False
        self.is_data_integrity_locked = False

        # 频率与重复订单状态
        self._idempotency_keys: Set[str] = set()
        self._orders_per_bar: Dict[str, int] = {}
        self._episode_order_count: Dict[str, int] = {}
        self._symbol_cooldown: Dict[Tuple[str, str], str] = {}

    def trigger_emergency_stop(self):
        self.is_emergency_stopped = True

    def release_emergency_stop(self):
        self.is_emergency_stopped = False

    def trigger_data_integrity_lock(self):
        self.is_data_integrity_locked = True

    def release_data_integrity_lock(self):
        self.is_data_integrity_locked = False

    def validate_intent(
        self,
        intent: TradeIntent,
        account: Account,
        position: Position,
        current_bar: BarData,
        next_bar_open: Optional[float] = None,
        total_position_market_value: float = 0.0,
        episode_id: str = "",
    ) -> RiskDecision:
        """Validate intent against hard risk rules and A-share trading mechanisms."""

        if self.is_emergency_stopped:
            return RiskDecision(
                passed=False,
                reason="[RK00] 紧急停止状态已触发，系统禁止任何新开仓或委托交易",
                rule_ids=["RK00"],
            )

        if self.is_data_integrity_locked:
            return RiskDecision(
                passed=False,
                reason="[RK09] 数据完整性锁定，行情数据异常，禁止任何交易",
                rule_ids=["RK09"],
            )

        if account.max_drawdown >= self.max_drawdown_limit:
            return RiskDecision(
                passed=False,
                reason=f"[RK05] 账户当前最大回撤 {account.max_drawdown*100:.1f}% 触及风控硬阈值，禁止新开仓",
                rule_ids=["RK05"],
            )

        if intent.action in (ActionType.HOLD, ActionType.WAIT):
            return RiskDecision(passed=True, reason="观望或持有指令通过", rule_ids=["RK01"])

        if current_bar.is_suspended:
            return RiskDecision(
                passed=False,
                reason="[PA01] 标的处于停牌或无成交状态，禁止提交任何买卖指令",
                rule_ids=["PA01"],
            )

        # 非法价格
        if intent.limit_price is not None and intent.limit_price <= 0:
            return RiskDecision(
                passed=False,
                reason="[RK08] 非法价格：limit_price 必须大于 0",
                rule_ids=["RK08"],
            )

        est_price = next_bar_open if next_bar_open is not None else current_bar.close

        # 重复订单（幂等键）
        idem_key = f"{episode_id}|{current_bar.symbol}|{intent.action.value}|{current_bar.dt}|{intent.order_type.value}"
        if idem_key in self._idempotency_keys:
            return RiskDecision(
                passed=False,
                reason="[RK06] 重复订单：相同 episode/symbol/action/bar 已提交过",
                rule_ids=["RK06"],
            )

        # 订单频率
        bar_key = f"{episode_id}|{current_bar.dt}"
        if self._orders_per_bar.get(bar_key, 0) >= self.max_orders_per_bar:
            return RiskDecision(
                passed=False,
                reason=f"[RK07] 订单频率超限：单根K线最多 {self.max_orders_per_bar} 笔订单",
                rule_ids=["RK07"],
            )
        if self._episode_order_count.get(episode_id, 0) >= self.max_orders_per_episode:
            return RiskDecision(
                passed=False,
                reason=f"[RK07] 订单频率超限：本局最多 {self.max_orders_per_episode} 笔订单",
                rule_ids=["RK07"],
            )

        if intent.action == ActionType.BUY:
            limit_ratio = 0.05 if current_bar.is_st else (0.20 if (current_bar.symbol.startswith("300") or current_bar.symbol.startswith("688")) else 0.10)
            calc_limit_up = round(current_bar.close * (1.0 + limit_ratio), 2)

            # 涨停不可买入
            is_limit_up = False
            if current_bar.limit_up is not None and est_price >= current_bar.limit_up - 0.01:
                is_limit_up = True
            elif current_bar.open == current_bar.high and current_bar.close == current_bar.high:
                is_limit_up = True
            if is_limit_up:
                return RiskDecision(
                    passed=False,
                    reason=f"[RK04] 标的触发涨停封板，无法买入",
                    rule_ids=["RK04"],
                )

            # 单票仓位限制
            target_pct = min(intent.position_pct if intent.position_pct > 0 else 0.20, self.max_single_position_pct)
            max_capital = account.total_equity * target_pct
            available_cash = min(account.cash, max_capital)

            raw_shares = int(available_cash / (est_price * (1.0 + self.commission_rate)))
            shares = (raw_shares // 100) * 100

            if shares < 100:
                return RiskDecision(
                    passed=False,
                    reason=f"[RK02] 可用资金不足买入1手(100股)，单价 {est_price:.2f}",
                    rule_ids=["RK02"],
                )

            # 单票仓位
            projected_mv = position.market_value + shares * est_price
            if projected_mv / account.total_equity > self.max_single_position_pct + 0.01:
                return RiskDecision(
                    passed=False,
                    reason=f"[PS01] 拟开仓后单票仓位超上限 {self.max_single_position_pct*100:.0f}%",
                    rule_ids=["PS01"],
                )

            # 总仓位
            new_total_mv = total_position_market_value + shares * est_price
            if new_total_mv / account.total_equity > self.max_total_position_pct:
                return RiskDecision(
                    passed=False,
                    reason=f"[PS02] 拟开仓后总仓位超上限 {self.max_total_position_pct*100:.0f}%",
                    rule_ids=["PS02"],
                )

            self._record_order(episode_id, current_bar, intent, idem_key)
            return RiskDecision(
                passed=True, reason="买入风控校验通过",
                rule_ids=["RK01", "PS01", "PS02"], adjusted_volume=shares,
                estimated_cost=shares * est_price,
            )

        elif intent.action == ActionType.SELL:
            # T+1
            if position.available_volume < 100:
                return RiskDecision(
                    passed=False,
                    reason=f"[RK03] T+1规则拦截：可卖持仓 {position.available_volume} 股，今日买入不可卖出",
                    rule_ids=["RK03"],
                )

            limit_ratio = 0.05 if current_bar.is_st else (0.20 if (current_bar.symbol.startswith("300") or current_bar.symbol.startswith("688")) else 0.10)
            calc_limit_down = round(current_bar.close * (1.0 - limit_ratio), 2)

            is_limit_down = False
            if current_bar.limit_down is not None and est_price <= current_bar.limit_down + 0.01:
                is_limit_down = True
            elif current_bar.open == current_bar.low and current_bar.close == current_bar.low:
                is_limit_down = True
            if is_limit_down:
                return RiskDecision(
                    passed=False,
                    reason=f"[RK04] 标的跌停封死，无法卖出",
                    rule_ids=["RK04"],
                )

            if 0.0 < intent.position_pct < 1.0:
                raw_sell = int(position.available_volume * intent.position_pct)
                sell_shares = max(100, (raw_sell // 100) * 100)
                sell_shares = min(sell_shares, position.available_volume)
            else:
                sell_shares = position.available_volume

            self._record_order(episode_id, current_bar, intent, idem_key)
            return RiskDecision(
                passed=True, reason="卖出风控校验通过",
                rule_ids=["RK01", "EX01"], adjusted_volume=sell_shares,
                estimated_cost=sell_shares * est_price,
            )

        return RiskDecision(passed=False, reason="未知交易动作", rule_ids=["PA02"])

    def _record_order(self, episode_id: str, current_bar: BarData, intent: TradeIntent, idem_key: str):
        self._idempotency_keys.add(idem_key)
        bar_key = f"{episode_id}|{current_bar.dt}"
        self._orders_per_bar[bar_key] = self._orders_per_bar.get(bar_key, 0) + 1
        self._episode_order_count[episode_id] = self._episode_order_count.get(episode_id, 0) + 1

    def reset_episode_state(self, episode_id: str):
        """新局开始时清理该局的频率与幂等状态。"""
        self._episode_order_count[episode_id] = 0
        self._idempotency_keys = {k for k in self._idempotency_keys if not k.startswith(f"{episode_id}|")}
        self._orders_per_bar = {k: v for k, v in self._orders_per_bar.items() if not k.startswith(f"{episode_id}|")}
