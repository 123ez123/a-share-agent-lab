"""裸K价格行为确定性检测器。

所有检测器只使用当前时点及以前的数据（无未来泄漏）。
- MarketStructureDetector：上涨/下跌/震荡/不清晰
- KeyLevelDetector：支撑/压力区域识别
- PriceActionSignalDetector：Pinbar/假突破/突破/回踩/组合
- VolumeConfirmationAnalyzer：成交量确认/冲突
- ProfitSpaceAnalyzer：盈利空间与盈亏比
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from ashare_agent.schemas.models import BarData
from ashare_agent.price_action.models import (
    KeyLevel, MarketStructure, PriceActionSignal, VolumeConfirmation,
)


# ---------------------------------------------------------------------------
# 市场结构
# ---------------------------------------------------------------------------
class MarketStructureDetector:
    """识别 HH/HL（上涨）、LH/LL（下跌）、震荡、不清晰。"""

    def detect(self, bars: List[BarData], swing_size_pct: float = 0.05) -> MarketStructure:
        if len(bars) < 10:
            return MarketStructure(type="UNCLEAR", evidence=["数据不足"])

        closes = [b.close for b in bars]
        swings = self._find_swings(bars, swing_size_pct)
        highs = [s["price"] for s in swings if s["type"] == "high"]
        lows = [s["price"] for s in swings if s["type"] == "low"]

        evidence: List[str] = []
        if len(highs) >= 2 and len(lows) >= 2:
            hh = highs[-1] > highs[-2]
            hl = lows[-1] > lows[-2]
            lh = highs[-1] < highs[-2]
            ll = lows[-1] < lows[-2]
            if hh and hl:
                return MarketStructure(type="UPTREND", evidence=["Higher High", "Higher Low"])
            if lh and ll:
                return MarketStructure(type="DOWNTREND", evidence=["Lower High", "Lower Low"])

        # 震荡：价格在近期高低点区间内
        recent_high = max(b.high for b in bars[-20:])
        recent_low = min(b.low for b in bars[-20:])
        mid = (recent_high + recent_low) / 2
        cur = closes[-1]
        if recent_high > 0 and (recent_high - recent_low) / recent_high > swing_size_pct:
            if (cur - mid) / mid < 0.3:
                return MarketStructure(type="RANGE", evidence=[f"近期区间 {recent_low:.2f}-{recent_high:.2f}"])
        return MarketStructure(type="UNCLEAR", evidence=["高低点混乱或区间不足"])

    def _find_swings(self, bars: List[BarData], swing_size_pct: float) -> List[dict]:
        """识别已确认的波段高低点（pivot + 右侧确认，无未来泄漏）。"""
        swings: List[dict] = []
        n = len(bars)
        # 需要右侧 1 根确认，最后一个 bar 不能作为已确认 pivot
        for i in range(1, n - 1):
            b = bars[i]
            prev = bars[i - 1]
            nxt = bars[i + 1]
            # 高点 pivot
            if b.high >= prev.high and b.high >= nxt.high:
                swings.append({"type": "high", "price": b.high, "dt": b.dt})
            # 低点 pivot
            if b.low <= prev.low and b.low <= nxt.low:
                swings.append({"type": "low", "price": b.low, "dt": b.dt})
        return swings


# ---------------------------------------------------------------------------
# 关键位
# ---------------------------------------------------------------------------
class KeyLevelDetector:
    """识别支撑/压力区域，输出价格区域而非精确单价，无未来泄漏。"""

    def __init__(self, zone_width_pct: float = 0.02, min_reaction_count: int = 2):
        self.zone_width_pct = zone_width_pct
        self.min_reaction_count = min_reaction_count

    def detect(self, bars: List[BarData]) -> Tuple[List[KeyLevel], List[KeyLevel]]:
        if len(bars) < 20:
            return [], []

        # 找已确认波段高低点
        swings = self._swings(bars)
        supports: List[KeyLevel] = []
        resistances: List[KeyLevel] = []

        # 聚类低点 → 支撑区域
        lows = [s for s in swings if s["type"] == "low"]
        supports = self._cluster_levels(lows, "SUPPORT", bars)
        highs = [s for s in swings if s["type"] == "high"]
        resistances = self._cluster_levels(highs, "RESISTANCE", bars)
        return supports, resistances

    def _swings(self, bars: List[BarData]) -> List[dict]:
        swings: List[dict] = []
        n = len(bars)
        for i in range(1, n - 1):
            b = bars[i]
            prev = bars[i - 1]
            nxt = bars[i + 1]
            if b.high >= prev.high and b.high >= nxt.high:
                swings.append({"type": "high", "price": b.high, "dt": b.dt, "volume": b.volume})
            if b.low <= prev.low and b.low <= nxt.low:
                swings.append({"type": "low", "price": b.low, "dt": b.dt, "volume": b.volume})
        return swings

    def _cluster_levels(self, points: List[dict], level_type: str, bars: List[BarData]) -> List[KeyLevel]:
        """将相近的波段点聚类为关键位区域。"""
        levels: List[KeyLevel] = []
        used = set()
        for i, p in enumerate(points):
            if i in used:
                continue
            cluster = [p]
            used.add(i)
            for j, q in enumerate(points):
                if j in used or j == i:
                    continue
                ref = p["price"]
                if ref > 0 and abs(q["price"] - ref) / ref <= self.zone_width_pct:
                    cluster.append(q)
                    used.add(j)
            if len(cluster) < self.min_reaction_count:
                continue
            prices = [c["price"] for c in cluster]
            lo = min(prices)
            hi = max(prices)
            # 角色转换：曾经的压力是否变成支撑（或反之）
            role_switched = self._check_role_switch(cluster, level_type, bars)
            strength = "STRONG" if len(cluster) >= 3 else "MODERATE"
            levels.append(KeyLevel(
                level_id=f"{level_type}_{i}",
                lower=round(lo, 4), upper=round(hi, 4),
                type=level_type,
                strength=strength,
                first_seen_dt=min(c["dt"] for c in cluster),
                last_reaction_dt=max(c["dt"] for c in cluster),
                reaction_count=len(cluster),
                role_switched=role_switched,
                volume_evidence=any(c.get("volume", 0) > 0 for c in cluster),
                evidence=[f"{c['dt']} 反应于 {c['price']:.2f}" for c in cluster[:3]],
            ))
        return levels

    def _check_role_switch(self, cluster: List[dict], level_type: str, bars: List[BarData]) -> bool:
        """粗略判断支撑压力角色转换（简化，无未来泄漏）。"""
        return False


# ---------------------------------------------------------------------------
# 价格行为信号
# ---------------------------------------------------------------------------
class PriceActionSignalDetector:
    """识别 Pinbar、假突破、突破、回踩、组合信号。"""

    def __init__(self, lower_wick_body_ratio: float = 2.0, max_body_pct: float = 0.03):
        self.lower_wick_body_ratio = lower_wick_body_ratio
        self.max_body_pct = max_body_pct

    def detect(
        self,
        bars: List[BarData],
        supports: List[KeyLevel],
        resistances: List[KeyLevel],
    ) -> PriceActionSignal:
        if len(bars) < 2:
            return PriceActionSignal(type="NONE", location_valid=False)

        cur = bars[-1]
        body = abs(cur.close - cur.open)
        body_pct = body / cur.close if cur.close > 0 else 1.0
        lower_wick = min(cur.open, cur.close) - cur.low
        upper_wick = cur.high - max(cur.open, cur.close)

        # 看涨 Pinbar
        is_pinbar = (
            lower_wick > 0
            and body > 0
            and (lower_wick / body) >= self.lower_wick_body_ratio
            and body_pct <= self.max_body_pct
            and cur.close >= cur.low + (cur.high - cur.low) * 0.5
        )

        # 位置有效性：是否在支撑区附近
        near_support = self._near_level(cur, supports, "SUPPORT")

        if is_pinbar:
            if near_support:
                return PriceActionSignal(
                    type="BULLISH_PINBAR", location_valid=True,
                    evidence=["看涨 Pinbar", f"位于支撑区 {near_support.lower}-{near_support.upper}"],
                )
            return PriceActionSignal(type="BULLISH_PINBAR", location_valid=False, evidence=["Pinbar 但位置无效（非关键位）"])

        # 假突破支撑后收回
        if supports and cur.close > supports[0].lower and cur.low < supports[0].lower:
            return PriceActionSignal(type="FALSE_BREAK", location_valid=True, evidence=["跌破支撑后收回"])

        # 突破压力
        if resistances and cur.close > resistances[0].upper and bars[-2].close <= resistances[0].upper:
            return PriceActionSignal(type="BREAKOUT", location_valid=True, evidence=["收盘站上压力区"])

        # 突破回踩
        if supports and bars[-2].close > supports[0].upper and supports[0].lower <= cur.close <= supports[0].upper:
            return PriceActionSignal(type="RETEST", location_valid=True, evidence=["回踩原压力区"])

        return PriceActionSignal(type="NONE", location_valid=False)

    def _near_level(self, bar: BarData, levels: List[KeyLevel], level_type: str) -> Optional[KeyLevel]:
        for lv in levels:
            if lv.type == level_type and lv.lower - lv.lower * 0.01 <= bar.low <= lv.upper + lv.upper * 0.01:
                return lv
        return None


# ---------------------------------------------------------------------------
# 成交量确认
# ---------------------------------------------------------------------------
class VolumeConfirmationAnalyzer:
    """成交量确认/中性/冲突。"""

    def __init__(self, volume_lookback: int = 20, volume_multiplier: float = 1.5):
        self.volume_lookback = volume_lookback
        self.volume_multiplier = volume_multiplier

    def analyze(self, bars: List[BarData], signal_type: str) -> VolumeConfirmation:
        if len(bars) < 5:
            return VolumeConfirmation(status="NEUTRAL", evidence=["数据不足"])
        cur = bars[-1]
        recent = [b.volume for b in bars[-self.volume_lookback:]]
        median = sorted(recent)[len(recent) // 2] if recent else 0

        if signal_type in ("BREAKOUT", "BULLISH_PINBAR", "FALSE_BREAK", "RETEST"):
            if median > 0 and cur.volume >= median * self.volume_multiplier:
                return VolumeConfirmation(status="CONFIRMED", evidence=[f"放量 {cur.volume:.0f} ≥ {median*self.volume_multiplier:.0f}"])
            if median > 0 and cur.volume <= median * 0.5:
                return VolumeConfirmation(status="CONFLICTING", evidence=["缩量，量价不配合"])
        return VolumeConfirmation(status="NEUTRAL", evidence=["量能中性"])


# ---------------------------------------------------------------------------
# 盈利空间
# ---------------------------------------------------------------------------
class ProfitSpaceAnalyzer:
    """计算盈利空间、风险空间与盈亏比。"""

    def __init__(self, min_reward_risk_ratio: float = 1.5):
        self.min_reward_risk_ratio = min_reward_risk_ratio

    def analyze(
        self,
        entry_price: float,
        stop_price: float,
        resistances: List[KeyLevel],
        supports: List[KeyLevel],
    ) -> dict:
        """返回 reward/risk 分析与是否满足盈亏比。"""
        target = None
        for r in resistances:
            if r.mid > entry_price:
                target = r
                break
        reward = (target.mid - entry_price) if target else None
        risk = (entry_price - stop_price) if entry_price > stop_price else None

        ratio = None
        if reward is not None and risk is not None and risk > 0:
            ratio = reward / risk

        return {
            "entry_price": entry_price,
            "stop_price": stop_price,
            "target_price": target.mid if target else None,
            "target_level_id": target.level_id if target else None,
            "reward": reward,
            "risk": risk,
            "reward_risk_ratio": ratio,
            "sufficient": ratio is not None and ratio >= self.min_reward_risk_ratio,
        }
