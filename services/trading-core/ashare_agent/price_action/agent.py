"""裸K价格行为交易 Agent（完整持仓状态机）。

决策顺序：市场结构 → 关键位 → 信号 → 成交量 → 空间 → 风险 → 持仓状态 → 动作。

状态机：FLAT / PENDING_ENTRY / LONG_T1_LOCKED / LONG_AVAILABLE / CLOSED
动作：WATCH / BUY / HOLD / ADD / REDUCE / SELL / CANCEL
"""
from __future__ import annotations

from typing import List, Optional

from ashare_agent.schemas.models import BarData, Position
from ashare_agent.price_action.models import (
    PriceActionAnalysis, KeyLevel, MarketStructure, PriceActionSignal,
    VolumeConfirmation, PositionContext,
)
from ashare_agent.price_action.detectors import (
    MarketStructureDetector, KeyLevelDetector, PriceActionSignalDetector,
    VolumeConfirmationAnalyzer, ProfitSpaceAnalyzer,
)


# Setup 优先级（PROVISIONAL，可配置）
SETUP_PRIORITY = {
    "RETEST": 5,          # 突破回踩确认
    "FALSE_BREAK": 4,     # 支撑假突破收回
    "BULLISH_PINBAR": 3,  # 关键位 Pinbar
    "BREAKOUT": 2,        # 直接突破
    "COMBINATION": 1,     # 普通组合
    "NONE": 0,
}


class PriceActionAgent:
    """确定性裸K价格行为决策 Agent（完整持仓状态机）。"""

    def __init__(
        self,
        zone_width_pct: float = 0.02,
        min_reaction_count: int = 2,
        lower_wick_body_ratio: float = 2.0,
        max_body_pct: float = 0.03,
        volume_lookback: int = 20,
        volume_multiplier: float = 1.5,
        min_reward_risk_ratio: float = 1.5,
        min_warmup_bars: int = 250,
        forced_review_days: int = 60,
        stop_buffer_pct: float = 0.005,
        account_risk_per_trade: float = 0.005,
    ):
        self.structure = MarketStructureDetector()
        self.key_levels = KeyLevelDetector(zone_width_pct, min_reaction_count)
        self.signals = PriceActionSignalDetector(lower_wick_body_ratio, max_body_pct)
        self.volume = VolumeConfirmationAnalyzer(volume_lookback, volume_multiplier)
        self.profit = ProfitSpaceAnalyzer(min_reward_risk_ratio)
        self.min_warmup_bars = min_warmup_bars
        self.min_reward_risk_ratio = min_reward_risk_ratio
        self.forced_review_days = forced_review_days
        self.stop_buffer_pct = stop_buffer_pct
        self.account_risk_per_trade = account_risk_per_trade

    def analyze(
        self,
        visible_bars: List[BarData],
        position: Optional[PositionContext] = None,
    ) -> PriceActionAnalysis:
        """对截止当前时点的可见行情 + 持仓上下文做价格行为决策。"""
        pos = position or PositionContext()
        analysis = PriceActionAnalysis(
            market_structure=MarketStructure(type="UNCLEAR", evidence=[]),
            signal=PriceActionSignal(type="NONE"),
            volume_confirmation=VolumeConfirmation(status="NEUTRAL"),
            method_rule_ids=["PA00"],
            position_context=pos.model_dump(),
        )

        if len(visible_bars) < self.min_warmup_bars:
            analysis.missing_information.append(f"数据不足 {len(visible_bars)} < {self.min_warmup_bars}")
            analysis.action = "WATCH"
            analysis.reasons.append("历史K线不足，无法构建可靠关键位")
            analysis.method_rule_ids.append("KL04")
            return analysis

        structure = self.structure.detect(visible_bars)
        analysis.market_structure = structure

        supports, resistances = self.key_levels.detect(visible_bars)
        analysis.support_zones = supports
        analysis.resistance_zones = resistances

        cur = visible_bars[-1]
        analysis.nearest_support = self._nearest(supports, cur.low)
        analysis.nearest_resistance = self._nearest(resistances, cur.close)

        signal = self.signals.detect(visible_bars, supports, resistances)
        analysis.signal = signal

        # Setup 去重：primary_setup + secondary_evidence
        self._assign_primary_setup(analysis)

        vol = self.volume.analyze(visible_bars, signal.type)
        analysis.volume_confirmation = vol

        # 盈利空间与风险（仅空仓买点或加仓时计算）
        if pos.state in ("FLAT", "LONG_AVAILABLE") and signal.type != "NONE" and signal.location_valid:
            entry = cur.close
            invalidation, invalidation_reason = self._compute_invalidation(cur, supports, signal.type, visible_bars)
            if invalidation:
                # 结构止损 = 失效位置 × (1 - buffer)，buffer 是失效位置之外的缓冲，不以入场价为基准
                stop = round(invalidation * (1 - self.stop_buffer_pct), 4)
                if entry > stop:
                    ps = self.profit.analyze(entry, stop, resistances, supports)
                    analysis.stop_plan = {
                        "price": stop,
                        "invalidation_price": invalidation,
                        "invalidation_reason": invalidation_reason,
                    }
                    analysis.target_plan = {"price": ps["target_price"], "key_level_id": ps["target_level_id"]}
                    analysis.reward_risk_ratio = ps["reward_risk_ratio"]
                    analysis.provisional_parameters_used.append("min_reward_risk_ratio")
                    analysis.provisional_parameters_used.append("stop_buffer_pct")

        # 决策（持仓状态机）
        self._decide(analysis, structure, signal, vol, pos, cur, supports, resistances)
        return analysis

    def _assign_primary_setup(self, analysis: PriceActionAnalysis):
        """同 bar 多信号去重：只保留一个 primary_setup，其余为 secondary_evidence。"""
        sig = analysis.signal
        if sig.type == "NONE":
            analysis.primary_setup = None
            return
        # 当前检测器只返回单一信号，此处为未来多信号去重预留；
        # primary_setup 就是当前信号，secondary 为空
        analysis.primary_setup = sig.type
        analysis.secondary_evidence = []

    def _nearest(self, levels: List[KeyLevel], price: float) -> Optional[KeyLevel]:
        best = None
        for lv in levels:
            if best is None or abs(lv.mid - price) < abs(best.mid - price):
                best = lv
        return best

    def _compute_invalidation(
        self,
        bar: BarData,
        supports: List[KeyLevel],
        signal_type: str,
        bars: List[BarData],
    ):
        """按 Setup 类型计算结构失效位置（invalidation_price）与理由。

        不以入场价为基准做固定百分比止损。结构失效位置来自价格行为本身。
        """
        # BULLISH_PINBAR：min(pinbar_low, support_zone_lower, nearest_confirmed_swing_low)
        if signal_type == "BULLISH_PINBAR":
            candidates = [bar.low]
            if supports:
                candidates.append(supports[0].lower)
            swing_low = self._nearest_confirmed_swing_low(bars)
            if swing_low:
                candidates.append(swing_low)
            invalidation = min(candidates)
            return invalidation, "Pinbar低点/支撑区下沿/最近确认波段低点"

        # FALSE_BREAK：假突破最低点之外
        if signal_type == "FALSE_BREAK":
            return bar.low, "假突破最低点"

        # BREAKOUT：原压力区下沿 / 突破K线低点 / 突破前最近支撑
        if signal_type == "BREAKOUT":
            candidates = [bar.low]
            if supports:
                candidates.append(supports[0].lower)
            invalidation = min(candidates)
            return invalidation, "突破K线低点/原压力区下沿"

        # RETEST：回踩低点 / 角色转换支撑下沿 / 最近波段低点
        if signal_type == "RETEST":
            candidates = [bar.low]
            if supports:
                candidates.append(supports[0].lower)
            swing_low = self._nearest_confirmed_swing_low(bars)
            if swing_low:
                candidates.append(swing_low)
            invalidation = min(candidates)
            return invalidation, "回踩低点/角色转换支撑下沿/最近波段低点"

        return None, "无结构失效位置"

    def _nearest_confirmed_swing_low(self, bars: List[BarData]) -> Optional[float]:
        """最近的已确认波段低点（pivot + 右侧确认）。"""
        if len(bars) < 3:
            return None
        for i in range(len(bars) - 2, 0, -1):
            b = bars[i]
            if b.low <= bars[i - 1].low and b.low <= bars[i + 1].low:
                return b.low
        return None

    def _decide(
        self,
        analysis: PriceActionAnalysis,
        structure,
        signal,
        vol,
        pos: PositionContext,
        cur: BarData,
        supports: List[KeyLevel],
        resistances: List[KeyLevel],
    ):
        """持仓状态机决策。"""
        state = pos.state

        # ==== FLAT（空仓）====
        if state == "FLAT":
            self._decide_flat(analysis, structure, signal, vol, cur, supports, resistances)
            return

        # ==== PENDING_ENTRY（订单未成交）====
        # 订单挂起中，等待下一交易日撮合。取消与否由回放引擎根据跳空/风控判断，
        # 不因「当前 bar 无新信号」就 CANCEL。
        if state == "PENDING_ENTRY":
            analysis.action = "HOLD"
            analysis.reasons.append("订单挂起中，等待下一交易日成交或取消")
            return

        # ==== LONG_T1_LOCKED（买入当日不可卖）====
        if state == "LONG_T1_LOCKED":
            analysis.action = "HOLD"
            analysis.reasons.append("T+1 锁定，当日不可卖（EN06）")
            analysis.method_rule_ids.append("EN06")
            # 记录 T1 不可卖风险
            if pos.entry_invalidation_price and cur.close < pos.entry_invalidation_price:
                analysis.missing_information.append("T1_UNSELLABLE_RISK")
                analysis.reasons.append("买入当日跌破失效位置，T+1 不可卖（T1_UNSELLABLE_RISK）")
            return

        # ==== LONG_AVAILABLE（可卖持仓）====
        self._decide_long(analysis, structure, signal, vol, pos, cur, supports, resistances)

    def _decide_flat(self, analysis, structure, signal, vol, cur, supports, resistances):
        """空仓决策：WATCH 或 BUY。"""
        if signal.type == "BULLISH_PINBAR" and not signal.location_valid:
            analysis.action = "WATCH"
            analysis.reasons.append("Pinbar 未出现在关键位附近（NT01/SG02）")
            analysis.method_rule_ids.append("NT01")
            return

        if analysis.reward_risk_ratio is not None and analysis.reward_risk_ratio < self.min_reward_risk_ratio:
            analysis.action = "WATCH"
            analysis.reasons.append(f"盈亏比 {analysis.reward_risk_ratio:.2f} < {self.min_reward_risk_ratio}（PF03）")
            analysis.method_rule_ids.append("PF03")
            return

        if structure.type == "DOWNTREND":
            analysis.action = "WATCH"
            analysis.reasons.append("下跌结构中不主动抄底（MR02）")
            analysis.method_rule_ids.append("MR02")
            return

        if structure.type == "UNCLEAR":
            analysis.action = "WATCH"
            analysis.reasons.append("结构不清晰，不强行交易（MR04）")
            analysis.method_rule_ids.append("MR04")
            return

        if signal.location_valid and signal.type in ("BULLISH_PINBAR", "FALSE_BREAK", "BREAKOUT", "RETEST"):
            if vol.status == "CONFLICTING":
                analysis.action = "WATCH"
                analysis.reasons.append("量价冲突，降低信号质量（VL04）")
                analysis.method_rule_ids.append("VL04")
                return
            analysis.action = "BUY"
            analysis.confidence = 65
            analysis.position_pct = 0.2
            analysis.method_rule_ids.extend(["PA00", "PA01", "PA02", "PA03", "PA04", "EN01", "EN02"])
            analysis.reasons.append(f"有效{signal.type}信号 + 结构{structure.type} + 空间满足")
            return

        analysis.action = "WATCH"
        analysis.reasons.append("无有效交易信号（PA05）")
        analysis.method_rule_ids.append("PA05")

    def _decide_long(self, analysis, structure, signal, vol, pos, cur, supports, resistances):
        """可卖持仓决策：HOLD / ADD / REDUCE / SELL。"""
        # 60日强制复核（不机械卖出）
        if pos.holding_days >= self.forced_review_days:
            analysis.missing_information.append("MANDATORY_REVIEW")
            analysis.reasons.append(f"持仓 {pos.holding_days} 日，触发强制复核（EX05）")
            analysis.method_rule_ids.append("EX05")

        # SELL 触发：跌破结构止损/入场逻辑失效支撑
        if pos.entry_invalidation_price and cur.close < pos.entry_invalidation_price:
            analysis.action = "SELL"
            analysis.reasons.append(f"收盘 {cur.close:.2f} 跌破失效位置 {pos.entry_invalidation_price:.2f}（EX01/EX02）")
            analysis.method_rule_ids.extend(["EX01", "EX02"])
            return

        # SELL 触发：持仓结构转明确下跌
        if structure.type == "DOWNTREND":
            analysis.action = "SELL"
            analysis.reasons.append("持仓结构由上涨转为明确下跌（MR02）")
            analysis.method_rule_ids.append("MR02")
            return

        # REDUCE 触发：接近第一压力目标 + 看跌信号
        if pos.first_target_zone and cur.close >= pos.first_target_zone.lower:
            if signal.type in ("BEARISH",) or (analysis.nearest_resistance and cur.close >= analysis.nearest_resistance.lower):
                analysis.action = "REDUCE"
                analysis.reasons.append("到达第一压力目标，出现看跌信号，部分减仓（EX03/EX04）")
                analysis.method_rule_ids.extend(["EX03", "EX04"])
                return
            # 到达目标但未失效 → 保护利润可 REDUCE
            if pos.unrealized_return > 0.05:
                analysis.action = "REDUCE"
                analysis.reasons.append("到达第一压力目标，较大浮盈，部分保护（EX04）")
                analysis.method_rule_ids.append("EX04")
                return

        # ADD 触发：盈利 + 新有效结构 + 空间足够
        if (
            pos.unrealized_return > 0
            and signal.location_valid
            and signal.type in ("BREAKOUT", "RETEST", "BULLISH_PINBAR")
            and vol.status != "CONFLICTING"
            and (analysis.reward_risk_ratio is None or analysis.reward_risk_ratio >= self.min_reward_risk_ratio)
        ):
            analysis.action = "ADD"
            analysis.confidence = 60
            analysis.position_pct = 0.1
            analysis.reasons.append(f"盈利持仓 + 新{signal.type}信号 + 空间满足，加仓（PY01）")
            analysis.method_rule_ids.extend(["PY01", "PY04"])
            return

        # 亏损摊平禁止（PY02）
        if signal.location_valid and pos.unrealized_return <= 0:
            analysis.action = "HOLD"
            analysis.reasons.append("持仓亏损中，不加仓（PY02/NT10）")
            analysis.method_rule_ids.extend(["PY02", "NT10"])
            return

        # HOLD：原逻辑未失效
        analysis.action = "HOLD"
        analysis.reasons.append("持仓逻辑未失效，继续持有（PA05）")
        analysis.method_rule_ids.append("PA05")
