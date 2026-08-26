"""完整价格行为交易回放引擎（连续持仓状态机）。

按时间顺序连续处理，维护真实持仓状态：
FLAT → PENDING_ENTRY → LONG_T1_LOCKED → LONG_AVAILABLE → CLOSED

禁止每天独立判断后丢弃前一天持仓状态。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ashare_agent.schemas.models import BarData
from ashare_agent.price_action.models import PositionContext, PriceActionAnalysis
from ashare_agent.price_action.agent import PriceActionAgent


@dataclass
class TradeRecord:
    """一笔完整往返交易（买入→卖出）。"""
    symbol: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    quantity: int
    setup: str
    holding_days: int
    return_pct: float
    exit_reason: str
    add_count: int = 0


@dataclass
class BacktestStats:
    action_counts: Dict[str, int] = field(default_factory=dict)
    trades: List[TradeRecord] = field(default_factory=list)
    setup_counts: Dict[str, int] = field(default_factory=dict)
    exit_reasons: Dict[str, int] = field(default_factory=dict)
    total_candidates: int = 0
    rejected_profit_space: int = 0
    rejected_volume: int = 0
    rejected_risk: int = 0


class PositionTracker:
    """维护单只股票的持仓状态。"""

    def __init__(self):
        self.reset()

    def reset(self):
        self.state = "FLAT"
        self.quantity = 0
        self.available_quantity = 0
        self.average_cost = None
        self.entry_date = None
        self.entry_price = None
        self.entry_setup = None
        self.entry_invalidation = None
        self.first_target = None
        self.add_count = 0
        self.mfe = 0.0
        self.mae = 0.0

    def to_context(self, bars: List[BarData]) -> PositionContext:
        cur = bars[-1]
        holding_days = 0
        unrealized = 0.0
        if self.entry_price and self.entry_date:
            # 计算持仓天数（粗略，按 bar 索引差）
            entry_idx = None
            for i, b in enumerate(bars):
                if b.dt == self.entry_date:
                    entry_idx = i
            if entry_idx is not None:
                holding_days = len(bars) - 1 - entry_idx
            unrealized = (cur.close - self.entry_price) / self.entry_price if self.entry_price else 0.0

        return PositionContext(
            state=self.state,
            quantity=self.quantity,
            available_quantity=self.available_quantity,
            average_cost=self.average_cost,
            initial_entry_date=self.entry_date,
            holding_days=holding_days,
            unrealized_return=unrealized,
            max_favorable_excursion=self.mfe,
            max_adverse_excursion=self.mae,
            entry_setup=self.entry_setup,
            entry_invalidation_price=self.entry_invalidation,
            add_count=self.add_count,
        )

    def update_mfe_mae(self, bars: List[BarData]):
        if not self.entry_price:
            return
        cur = bars[-1]
        ret = (cur.close - self.entry_price) / self.entry_price if self.entry_price else 0.0
        self.mfe = max(self.mfe, ret)
        self.mae = min(self.mae, ret)


def run_full_backtest(symbol: str, bars: List[BarData], agent: PriceActionAgent) -> BacktestStats:
    """对单只股票做完整持仓状态机回放。"""
    stats = BacktestStats()
    tracker = PositionTracker()
    pending_entry_price = None
    pending_entry_stop = None

    for i in range(agent.min_warmup_bars, len(bars)):
        window = bars[: i + 1]
        ctx = tracker.to_context(window)
        tracker.update_mfe_mae(window)

        analysis = agent.analyze(window, ctx)
        action = analysis.action
        stats.action_counts[action] = stats.action_counts.get(action, 0) + 1

        cur = bars[i]
        prev = bars[i - 1] if i > 0 else None

        # ==== 状态机转换 ====
        if tracker.state == "FLAT":
            if action == "BUY" and analysis.signal.location_valid:
                stats.total_candidates += 1
                stats.setup_counts[analysis.primary_setup or "NONE"] = stats.setup_counts.get(analysis.primary_setup or "NONE", 0) + 1
                # 下一日成交（用下一根 bar 开盘，简化用当前收盘作为成交参考）
                tracker.state = "PENDING_ENTRY"
                pending_entry_price = cur.close
                pending_entry_stop = analysis.stop_plan.get("price")

        elif tracker.state == "PENDING_ENTRY":
            if action == "CANCEL":
                tracker.reset()
                stats.action_counts["CANCEL"] = stats.action_counts.get("CANCEL", 0) + 1
            else:
                # 下一日成交
                fill_price = cur.open if prev else cur.close
                # 跳空破坏盈亏比（简化：开盘价高于计划入场价 3% 视为跳空失效）
                if pending_entry_price and fill_price > pending_entry_price * 1.03:
                    tracker.reset()
                    stats.action_counts["CANCEL"] = stats.action_counts.get("CANCEL", 0) + 1
                    stats.rejected_profit_space += 1
                else:
                    tracker.state = "LONG_T1_LOCKED"
                    tracker.quantity = max(100, int(20000 / fill_price) // 100 * 100)
                    tracker.average_cost = fill_price
                    tracker.entry_date = cur.dt
                    tracker.entry_price = fill_price
                    tracker.entry_setup = analysis.primary_setup
                    tracker.entry_invalidation = pending_entry_stop
                    tracker.first_target = analysis.target_plan.get("price")

        elif tracker.state == "LONG_T1_LOCKED":
            # 次日进入可卖
            tracker.state = "LONG_AVAILABLE"
            tracker.available_quantity = tracker.quantity

        elif tracker.state == "LONG_AVAILABLE":
            if action == "SELL":
                fill_price = cur.open if prev else cur.close
                entry = tracker.entry_price or fill_price
                ret = (fill_price - entry) / entry if entry else 0.0
                holding_days = max(1, i - max(0, len([b for b in bars if b.dt <= tracker.entry_date]) - 1))
                trade = TradeRecord(
                    symbol=symbol, entry_date=tracker.entry_date or cur.dt, exit_date=cur.dt,
                    entry_price=entry, exit_price=fill_price, quantity=tracker.quantity,
                    setup=tracker.entry_setup or "NONE", holding_days=tracker.to_context(window).holding_days,
                    return_pct=round(ret * 100, 2), exit_reason="SELL", add_count=tracker.add_count,
                )
                stats.trades.append(trade)
                stats.exit_reasons["SELL"] = stats.exit_reasons.get("SELL", 0) + 1
                tracker.reset()
            elif action == "REDUCE":
                # 减仓一半
                tracker.quantity = max(0, tracker.quantity - tracker.quantity // 2)
                stats.exit_reasons["REDUCE"] = stats.exit_reasons.get("REDUCE", 0) + 1
                if tracker.quantity == 0:
                    tracker.reset()
            elif action == "ADD":
                # 加仓（盈利状态，规模递减）
                tracker.add_count += 1
                tracker.quantity += max(100, (20000 / (cur.close or 1)) // 100 * 100) // (tracker.add_count + 1) // 100 * 100
                stats.exit_reasons["ADD"] = stats.exit_reasons.get("ADD", 0) + 1

    # 遍历结束强制平仓（未平仓的）
    if tracker.state in ("LONG_AVAILABLE", "LONG_T1_LOCKED") and tracker.quantity > 0:
        fill_price = bars[-1].close
        entry = tracker.entry_price or fill_price
        ret = (fill_price - entry) / entry if entry else 0.0
        trade = TradeRecord(
            symbol=symbol, entry_date=tracker.entry_date or bars[-1].dt, exit_date=bars[-1].dt,
            entry_price=entry, exit_price=fill_price, quantity=tracker.quantity,
            setup=tracker.entry_setup or "NONE", holding_days=tracker.to_context(bars).holding_days,
            return_pct=round(ret * 100, 2), exit_reason="END_OF_DATA", add_count=tracker.add_count,
        )
        stats.trades.append(trade)
        stats.exit_reasons["END_OF_DATA"] = stats.exit_reasons.get("END_OF_DATA", 0) + 1

    return stats
