"""Indicator calculator: calculates technical indicators strictly on past/current data without lookahead bias."""
from __future__ import annotations

from typing import List, Optional
import numpy as np
from ashare_agent.schemas.models import BarData, MaskedBarData


class IndicatorCalculator:
    """Computes technical indicators on a sequential bar series up to the current index."""

    @staticmethod
    def calculate_masked_bar(bars: List[BarData], current_idx: int, step_index: int) -> MaskedBarData:
        """
        Calculate technical indicators for bar at current_idx using ONLY bars[0 : current_idx + 1].
        Strictly guarantees NO FUTURE LEAKAGE.
        """
        if current_idx < 0 or current_idx >= len(bars):
            raise ValueError(f"Index {current_idx} out of range [0, {len(bars)-1}]")

        visible_bars = bars[: current_idx + 1]
        cur = visible_bars[-1]
        closes = [b.close for b in visible_bars]
        volumes = [b.volume for b in visible_bars]

        def get_ma(series: List[float], window: int) -> Optional[float]:
            if len(series) < window:
                return None
            return round(float(np.mean(series[-window:])), 2)

        ma5 = get_ma(closes, 5)
        ma10 = get_ma(closes, 10)
        ma20 = get_ma(closes, 20)
        ma60 = get_ma(closes, 60)
        vol_ma5 = get_ma(volumes, 5)
        vol_ma10 = get_ma(volumes, 10)

        # pct_chg from previous close
        if len(closes) >= 2 and closes[-2] > 0:
            pct_chg = round((cur.close - closes[-2]) / closes[-2] * 100, 2)
        else:
            pct_chg = 0.0

        # amplitude
        amplitude = 0.0
        if len(closes) >= 2 and closes[-2] > 0:
            amplitude = round((cur.high - cur.low) / closes[-2] * 100, 2)

        # Distance to 20-day high and low
        window_20 = visible_bars[-20:]
        highest_20 = max([b.high for b in window_20])
        lowest_20 = min([b.low for b in window_20])
        dist_high_20 = round((cur.close - highest_20) / highest_20 * 100, 2) if highest_20 > 0 else 0.0
        dist_low_20 = round((cur.close - lowest_20) / lowest_20 * 100, 2) if lowest_20 > 0 else 0.0

        # Consecutive up / down days
        consecutive_up = 0
        consecutive_down = 0
        for i in range(len(closes) - 1, 0, -1):
            if closes[i] > closes[i - 1]:
                if consecutive_down > 0:
                    break
                consecutive_up += 1
            elif closes[i] < closes[i - 1]:
                if consecutive_up > 0:
                    break
                consecutive_down += 1
            else:
                break

        # Check limit up/down for standard A-share (approx 10%, 20% for ChiNext/STAR, 5% for ST)
        limit_ratio = 0.05 if cur.is_st else (0.20 if (cur.symbol.startswith("300") or cur.symbol.startswith("688")) else 0.10)
        prev_close = closes[-2] if len(closes) >= 2 else cur.open
        calc_limit_up = round(prev_close * (1.0 + limit_ratio), 2)
        calc_limit_down = round(prev_close * (1.0 - limit_ratio), 2)

        is_limit_up = (cur.close >= calc_limit_up - 0.01) and (cur.close == cur.high)
        is_limit_down = (cur.close <= calc_limit_down + 0.01) and (cur.close == cur.low)

        return MaskedBarData(
            step_index=step_index,
            open=cur.open,
            high=cur.high,
            low=cur.low,
            close=cur.close,
            volume=cur.volume,
            amount=cur.amount,
            ma5=ma5,
            ma10=ma10,
            ma20=ma20,
            ma60=ma60,
            vol_ma5=vol_ma5,
            vol_ma10=vol_ma10,
            pct_chg=pct_chg,
            amplitude=amplitude,
            turnover_rate=cur.turnover_rate,
            dist_high_20=dist_high_20,
            dist_low_20=dist_low_20,
            consecutive_up=consecutive_up,
            consecutive_down=consecutive_down,
            is_suspended=cur.is_suspended,
            is_limit_up=is_limit_up,
            is_limit_down=is_limit_down,
        )
