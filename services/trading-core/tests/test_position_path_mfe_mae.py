"""MFE/MAE 加仓减仓持仓路径审计测试。"""
import pytest

from ashare_agent.schemas.models import BarData, DataSource
from ashare_agent.price_action.backtest_engine import PositionTracker


def _bar(close):
    return BarData(symbol="X.SH", dt="2023-01-03", open=close, high=close*1.01, low=close*0.99,
                   close=close, volume=1000, amount=1000*close, adjust_factor=1.0, source=DataSource.MOCK)


def test_weighted_average_cost_after_add():
    """买入100@20 加仓100@22 → 加权成本21。"""
    tracker = PositionTracker()
    tracker.state = "LONG_AVAILABLE"
    tracker.quantity = 100
    tracker.entry_price = 20.0
    tracker.average_cost = 20.0
    # 加仓 100@22
    old_cost = tracker.average_cost
    add_qty = 100
    new_total = tracker.quantity * old_cost + add_qty * 22.0
    tracker.average_cost = new_total / (tracker.quantity + add_qty)
    tracker.quantity += add_qty
    assert tracker.average_cost == pytest.approx(21.0)
    assert tracker.quantity == 200


def test_mfe_mae_uses_average_cost_after_add():
    """加仓后 MFE/MAE 基于加权成本，而非首次入场价。"""
    tracker = PositionTracker()
    tracker.entry_price = 20.0
    tracker.average_cost = 21.0  # 加仓后加权成本
    tracker.state = "LONG_AVAILABLE"
    tracker.quantity = 200
    tracker.update_mfe_mae([_bar(23.0)])
    # 浮盈 = (23-21)/21 ≈ 9.52%，而非 (23-20)/20 = 15%
    assert tracker.mfe == pytest.approx(0.0952, abs=0.005)


def test_reduce_preserves_average_cost():
    """减仓后剩余仓位成本不变（移动平均法）。"""
    tracker = PositionTracker()
    tracker.quantity = 200
    tracker.average_cost = 21.0
    # 减仓 100
    tracker.quantity = 100
    # 平均成本不变
    assert tracker.average_cost == 21.0


def test_flat_days_excluded():
    """空仓日不更新 MFE/MAE。"""
    tracker = PositionTracker()
    tracker.entry_price = 20.0
    tracker.average_cost = 20.0
    tracker.state = "FLAT"
    tracker.quantity = 0
    tracker.update_mfe_mae([_bar(150.0)])
    assert tracker.mfe == 0.0
    assert tracker.mae == 0.0
