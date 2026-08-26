"""点时间动态复权（Point-in-Time adjustment）。

禁止使用「以今天为锚点的前复权价格」作为历史盲测输入。
对每个历史训练 episode，假设截止时间为 T，只能使用 trade_date <= T 的
原始价格和复权因子。

技术分析价格按截止时间 T 动态计算：
    adjusted_price(t, T) = raw_price(t) × adj_factor(t) ÷ adj_factor(T)

其中 t <= T。不得读取 T 之后的复权因子。

- 交易撮合、涨跌停、订单成交使用原始价格（raw）
- 技术指标使用截止 T 动态计算的复权价格（adjusted）
"""
from __future__ import annotations

from typing import List, Optional

from ashare_agent.schemas.models import BarData, DataSource


class CorporateActionUnsupported(Exception):
    """无法精确处理公司行为（如除权除息数据缺失）时抛出。"""


def adjusted_ohlc(bar: BarData, anchor_factor: float) -> BarData:
    """返回一根 bar 在截止时间 T（anchor_factor=adj_factor(T)）下的复权价 BarData。"""
    if bar.adjust_factor <= 0 or anchor_factor <= 0:
        # 复权因子缺失或非法 → 标记不支持，无法精确复权
        raise CorporateActionUnsupported(
            f"{bar.symbol} {bar.dt}: adj_factor={bar.adjust_factor}, anchor={anchor_factor}"
        )
    ratio = bar.adjust_factor / anchor_factor
    return bar.model_copy(update={
        "open": round(bar.open * ratio, 6),
        "high": round(bar.high * ratio, 6),
        "low": round(bar.low * ratio, 6),
        "close": round(bar.close * ratio, 6),
    })


def build_adjusted_series(
    bars: List[BarData],
    cutoff_dt: Optional[str] = None,
) -> List[BarData]:
    """构建截止 cutoff_dt 的点时间复权序列。

    - 只使用 trade_date <= cutoff_dt 的原始价格和复权因子
    - 锚点 = cutoff_dt 当日的复权因子 adj_factor(T)
    - 返回的 BarData 的 OHLC 为 adjusted 价格，volume/amount 保持原始
    - 若任一 bar 缺复权因子，抛 CorporateActionUnsupported
    """
    if not bars:
        return []

    # 只取 trade_date <= cutoff_dt 的 bar
    if cutoff_dt:
        bars = [b for b in bars if b.dt <= cutoff_dt]
    if not bars:
        return []

    anchor = bars[-1].adjust_factor  # 截止日 T 的复权因子
    adjusted: List[BarData] = []
    for b in bars:
        adjusted.append(adjusted_ohlc(b, anchor))
    return adjusted


def corporate_action_anchor(bars: List[BarData], cutoff_dt: Optional[str]) -> Optional[float]:
    """返回截止时间 T 的复权锚点 adj_factor(T)。"""
    if not bars:
        return None
    sub = [b for b in bars if cutoff_dt is None or b.dt <= cutoff_dt]
    if not sub:
        return None
    return sub[-1].adjust_factor
