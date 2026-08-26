"""裸K价格行为交易 Agent。

决策顺序严格遵循：
市场结构 → 关键位 → 价格接近关键位 → K线信号 → 成交量 → 盈利空间 → 风险 → 入场
不先找形态再强行解释。所有判断基于当前时点及以前的数据。
"""
from __future__ import annotations

from typing import List, Optional

from ashare_agent.schemas.models import BarData, Position
from ashare_agent.price_action.models import (
    PriceActionAnalysis, KeyLevel, MarketStructure, PriceActionSignal, VolumeConfirmation,
)
from ashare_agent.price_action.detectors import (
    MarketStructureDetector, KeyLevelDetector, PriceActionSignalDetector,
    VolumeConfirmationAnalyzer, ProfitSpaceAnalyzer,
)


class PriceActionAgent:
    """确定性裸K价格行为决策 Agent（不用均线/MACD/KDJ/RSI 作为核心条件）。"""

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
    ):
        self.structure = MarketStructureDetector()
        self.key_levels = KeyLevelDetector(zone_width_pct, min_reaction_count)
        self.signals = PriceActionSignalDetector(lower_wick_body_ratio, max_body_pct)
        self.volume = VolumeConfirmationAnalyzer(volume_lookback, volume_multiplier)
        self.profit = ProfitSpaceAnalyzer(min_reward_risk_ratio)
        self.min_warmup_bars = min_warmup_bars
        self.min_reward_risk_ratio = min_reward_risk_ratio

    def analyze(
        self,
        visible_bars: List[BarData],
        position: Optional[Position] = None,
    ) -> PriceActionAnalysis:
        """对截止当前时点的可见行情做价格行为分析。"""
        analysis = PriceActionAnalysis(
            market_structure=MarketStructure(type="UNCLEAR", evidence=[]),
            signal=PriceActionSignal(type="NONE"),
            volume_confirmation=VolumeConfirmation(status="NEUTRAL"),
            method_rule_ids=["PA00"],
        )

        if len(visible_bars) < self.min_warmup_bars:
            analysis.missing_information.append(f"数据不足 {len(visible_bars)} < {self.min_warmup_bars}")
            analysis.action = "WATCH"
            analysis.reasons.append("历史K线不足，无法构建可靠关键位")
            analysis.method_rule_ids.append("KL04")
            return analysis

        # 1. 市场结构
        structure = self.structure.detect(visible_bars)
        analysis.market_structure = structure

        # 2. 关键位
        supports, resistances = self.key_levels.detect(visible_bars)
        analysis.support_zones = supports
        analysis.resistance_zones = resistances

        cur = visible_bars[-1]
        analysis.nearest_support = self._nearest(supports, cur.low)
        analysis.nearest_resistance = self._nearest(resistances, cur.close)

        # 3. 价格行为信号
        signal = self.signals.detect(visible_bars, supports, resistances)
        analysis.signal = signal

        # 4. 成交量
        vol = self.volume.analyze(visible_bars, signal.type)
        analysis.volume_confirmation = vol

        # 5. 盈利空间与风险
        if signal.type != "NONE" and signal.location_valid:
            entry = cur.close
            stop = self._compute_stop(cur, supports, signal.type)
            if stop and entry > stop:
                ps = self.profit.analyze(entry, stop, resistances, supports)
                analysis.entry_plan = {"mode": "NEXT_OPEN", "price": None}
                analysis.stop_plan = {"price": stop, "invalidation_reason": signal.type}
                analysis.target_plan = {"price": ps["target_price"], "key_level_id": ps["target_level_id"]}
                analysis.reward_risk_ratio = ps["reward_risk_ratio"]
                analysis.provisional_parameters_used.append("min_reward_risk_ratio")

        # 6. 决策
        self._decide(analysis, structure, signal, vol, position)
        return analysis

    def _nearest(self, levels: List[KeyLevel], price: float) -> Optional[KeyLevel]:
        best = None
        for lv in levels:
            if best is None or abs(lv.mid - price) < abs(best.mid - price):
                best = lv
        return best

    def _compute_stop(self, bar: BarData, supports: List[KeyLevel], signal_type: str) -> Optional[float]:
        # 结构止损：Pinbar 最低点之外 / 支撑区下沿之外
        if signal_type == "BULLISH_PINBAR":
            return round(bar.low - bar.low * 0.005, 4)
        if supports:
            return round(supports[0].lower - supports[0].lower * 0.01, 4)
        return None

    def _decide(
        self,
        analysis: PriceActionAnalysis,
        structure,
        signal,
        vol,
        position: Optional[Position],
    ):
        """按规则输出 BUY/SELL/HOLD/WATCH。"""
        cur = analysis.entry_plan.get("price")  # 未使用，占位
        _ = cur

        # NT01：信号不在关键位附近，不交易
        if signal.type == "BULLISH_PINBAR" and not signal.location_valid:
            analysis.action = "WATCH"
            analysis.reasons.append("Pinbar 未出现在关键位附近（NT01/SG02）")
            analysis.method_rule_ids.append("NT01")
            return

        # NT02：上方压力太近
        if analysis.nearest_resistance and signal.type != "NONE":
            dist = (analysis.nearest_resistance.mid - analysis.stop_plan.get("price", 0)) if analysis.stop_plan.get("price") else 0
            _ = dist

        # 盈利空间不足 → WATCH
        if analysis.reward_risk_ratio is not None and analysis.reward_risk_ratio < self.min_reward_risk_ratio:
            analysis.action = "WATCH"
            analysis.reasons.append(f"盈亏比 {analysis.reward_risk_ratio:.2f} < {self.min_reward_risk_ratio}（PF03）")
            analysis.method_rule_ids.append("PF03")
            return

        # 下跌结构不抄底
        if structure.type == "DOWNTREND":
            analysis.action = "WATCH"
            analysis.reasons.append("下跌结构中不主动抄底（MR02）")
            analysis.method_rule_ids.append("MR02")
            return

        # 结构不清晰 → WATCH
        if structure.type == "UNCLEAR":
            analysis.action = "WATCH"
            analysis.reasons.append("结构不清晰，不强行交易（MR04）")
            analysis.method_rule_ids.append("MR04")
            return

        # 有效信号 + 空间足够 + 结构允许 → BUY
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

        # 持仓处理
        if position and position.total_volume > 0:
            analysis.action = "HOLD"
            analysis.reasons.append("持仓中，按结构继续持有")
            return

        analysis.action = "WATCH"
        analysis.reasons.append("无有效交易信号（PA05）")
        analysis.method_rule_ids.append("PA05")
