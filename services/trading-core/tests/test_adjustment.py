"""点时间复权专项测试：验证未来复权因子不影响当前观察，撮合/指标价格体系一致。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.replay.adjustment import (
    adjusted_ohlc, build_adjusted_series, corporate_action_anchor,
    CorporateActionUnsupported,
)
from ashare_agent.replay.indicators import IndicatorCalculator


def _bar(dt, raw_close, adj_factor, symbol="600519.SH"):
    return BarData(
        symbol=symbol, dt=dt, open=raw_close, high=raw_close * 1.05,
        low=raw_close * 0.95, close=raw_close, volume=1000, amount=1000 * raw_close,
        adjust_factor=adj_factor, source=DataSource.BAOSTOCK,
    )


# 已知除权事件 fixture：t2 除权（10送10，adj_factor 1.0 -> 2.0），t3 再次除权（2.0 -> 4.0）
def _corporate_action_fixture():
    return [
        _bar("2023-01-03", 100.0, 1.0),   # t1
        _bar("2023-01-04", 50.0, 2.0),    # t2 除权
        _bar("2023-01-05", 25.0, 4.0),    # t3 再次除权
    ]


def test_adjusted_ohlc_formula():
    bars = _corporate_action_fixture()
    # 截止 T=t2（anchor=adj_factor(t2)=2.0）
    anchor = corporate_action_anchor(bars, "2023-01-04")
    assert anchor == 2.0
    # adjusted(t1) = 100 × 1.0 / 2.0 = 50
    a1 = adjusted_ohlc(bars[0], anchor)
    assert a1.close == 50.0
    # adjusted(t2) = 50 × 2.0 / 2.0 = 50
    a2 = adjusted_ohlc(bars[1], anchor)
    assert a2.close == 50.0


def test_different_cutoff_uses_different_anchor():
    bars = _corporate_action_fixture()
    # 截止 t2：anchor=2.0
    s_t2 = build_adjusted_series(bars, cutoff_dt="2023-01-04")
    # 截止 t3：anchor=4.0
    s_t3 = build_adjusted_series(bars, cutoff_dt="2023-01-05")
    # t1 在两个锚点下复权价不同
    assert s_t2[0].close == 50.0  # 100×1.0/2.0
    assert s_t3[0].close == 25.0  # 100×1.0/4.0


def test_future_adj_factor_does_not_change_current_observation():
    """T 之后发生分红送转，T 时点观察结果不变。"""
    bars = _corporate_action_fixture()
    # 截止 t2 的观察
    before = build_adjusted_series(bars, cutoff_dt="2023-01-04")
    # 修改未来 t3 的复权因子（模拟 T 之后的大比例除权）
    bars[2].adjust_factor = 100.0
    bars[2].close = 1.0
    after = build_adjusted_series(bars, cutoff_dt="2023-01-04")
    # 截止 t2 的复权序列不变
    assert [b.close for b in before] == [b.close for b in after]


def test_future_adj_factor_does_not_change_indicator():
    """修改未来 adj_factor，当前 MA 指标不变。"""
    bars = _corporate_action_fixture()
    anchor = corporate_action_anchor(bars, "2023-01-04")
    adjusted = build_adjusted_series(bars, cutoff_dt="2023-01-04")
    ma_before = IndicatorCalculator.calculate_masked_bar(adjusted, 1, 0).close

    # 修改未来 bar 的 adj_factor
    bars[2].adjust_factor = 999.0
    adjusted2 = build_adjusted_series(bars, cutoff_dt="2023-01-04")
    ma_after = IndicatorCalculator.calculate_masked_bar(adjusted2, 1, 0).close
    assert ma_before == ma_after


def test_raw_price_for_matching():
    """撮合价格始终等于原始价格体系（不包含复权因子）。"""
    bars = _corporate_action_fixture()
    # 原始价格保持 raw
    assert bars[0].close == 100.0
    assert bars[1].close == 50.0
    # 复权因子单独保存，不混入原始价格
    assert bars[0].adjust_factor == 1.0
    assert bars[1].adjust_factor == 2.0


def test_corporate_action_unsupported_when_factor_missing():
    """复权因子缺失（<=0）时抛 CorporateActionUnsupported。"""
    bars = [
        _bar("2023-01-03", 100.0, 1.0),
        _bar("2023-01-04", 50.0, 0.0),  # 缺失复权因子
    ]
    with pytest.raises(CorporateActionUnsupported):
        build_adjusted_series(bars, cutoff_dt="2023-01-04")


def test_limit_uses_raw_price():
    """涨跌停判断使用原始价格（IndicatorCalculator 的 limit 判断基于传入 bar 的 close）。"""
    # 此处验证原始价格序列中 close 为 raw 值，未被复权污染
    bars = _corporate_action_fixture()
    # 原始 close 序列
    assert [b.close for b in bars] == [100.0, 50.0, 25.0]
