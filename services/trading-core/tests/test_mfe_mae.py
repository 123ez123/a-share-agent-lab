"""MFE/MAE 确定性计算测试。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.backtest_engine import PositionTracker


def _bars(closes):
    bars = []
    for i, c in enumerate(closes):
        bars.append(BarData(symbol="X.SH", dt=f"2023-{i//28+1:02d}-{i%28+1:02d}",
                            open=c, high=c*1.01, low=c*0.99, close=c, volume=1000,
                            amount=1000*c, adjust_factor=1.0, source=DataSource.MOCK))
    return bars


def test_mfe_mae_single_position():
    """单笔持仓：MFE=最高浮盈，MAE=最大浮亏。"""
    tracker = PositionTracker()
    tracker.entry_price = 100.0
    tracker.state = "LONG_AVAILABLE"
    tracker.quantity = 100
    # 价格路径：100 → 110 (MFE+10%) → 95 (MAE-5%) → 105
    closes = [100, 105, 110, 95, 105]
    for b in _bars(closes):
        tracker.update_mfe_mae([b])
    assert tracker.mfe == pytest.approx(0.10, abs=0.01)  # 110/100 - 1
    assert tracker.mae == pytest.approx(-0.05, abs=0.01)  # 95/100 - 1


def test_mfe_mae_ignores_flat_days():
    """空仓日不影响 MFE/MAE（只有持仓时才更新）。"""
    tracker = PositionTracker()
    tracker.entry_price = 100.0
    # 未持仓时不更新
    tracker.state = "FLAT"
    tracker.quantity = 0
    b = _bars([150])[0]  # 150 但空仓
    tracker.update_mfe_mae([b])
    assert tracker.mfe == 0.0
    assert tracker.mae == 0.0


def test_mfe_mae_manual_verifiable():
    """手工可验证：entry=20，路径 20→22→18→21，MFE=+10%, MAE=-10%。"""
    tracker = PositionTracker()
    tracker.entry_price = 20.0
    tracker.state = "LONG_AVAILABLE"
    tracker.quantity = 100
    for b in _bars([20, 22, 18, 21]):
        tracker.update_mfe_mae([b])
    assert tracker.mfe == pytest.approx(0.10, abs=0.01)
    assert tracker.mae == pytest.approx(-0.10, abs=0.01)


def test_mfe_mae_roundtrip_in_trade_record():
    """完整交易记录包含 MFE/MAE。"""
    from ashare_agent.price_action.backtest_engine import run_full_backtest
    from ashare_agent.price_action.agent import PriceActionAgent
    from ashare_agent.datafeeds.provider import MockDataProvider
    agent = PriceActionAgent(min_warmup_bars=20)
    bars = MockDataProvider(seed=7).download_bars("600519.SH", "2020-01-01", "2023-12-31")
    st = run_full_backtest("600519.SH", bars, agent)
    for t in st.trades:
        assert isinstance(t.mfe, float)
        assert isinstance(t.mae, float)
        # MFE >= 0, MAE <= 0（对有持仓的交易）
        assert t.mfe >= 0
        assert t.mae <= 0
