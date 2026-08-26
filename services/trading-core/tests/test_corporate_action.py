"""企业行动账户模型确定性测试：分红、红利税、FIFO、送转。"""
import pytest

from ashare_agent.portfolio.corporate_action import (
    dividend_tax_rate, compute_cash_dividend, apply_stock_distribution,
    PositionLotTracker,
)


def test_cash_dividend_basic():
    """持有1000股，税前每股派息0.5元（持股超1年免税）。"""
    before, tax, after = compute_cash_dividend(1000, 0.5, 400)
    assert before == pytest.approx(500.0)
    assert after == pytest.approx(500.0)  # 持股超1年免税


def test_tax_rate_20_percent():
    """持股20天 → 20%税。"""
    assert dividend_tax_rate(20) == 0.20
    before, tax, after = compute_cash_dividend(1000, 0.5, 20)
    assert tax == pytest.approx(100.0)  # 500 * 20%
    assert after == pytest.approx(400.0)


def test_tax_rate_10_percent():
    """持股40天 → 10%税。"""
    assert dividend_tax_rate(40) == 0.10
    before, tax, after = compute_cash_dividend(1000, 0.5, 40)
    assert tax == pytest.approx(50.0)
    assert after == pytest.approx(450.0)


def test_tax_rate_over_one_year_free():
    """持股超1年 → 免税。"""
    assert dividend_tax_rate(400) == 0.0


def test_fifo_tax_lots():
    """两个不同日期批次，FIFO 卖出计税。"""
    tracker = PositionLotTracker()
    tracker.add_lot(100, "2024-01-10", 10.0)  # 早批次
    tracker.add_lot(100, "2024-06-10", 12.0)  # 晚批次
    sold = tracker.sell_fifo(150, "2024-07-01")
    # FIFO：先卖早批次100股（持股约172天→10%税），再卖晚批次50股（持股约21天→20%税）
    assert sold[0][0] == 100
    assert sold[0][3] > 30  # 早批次持股超30天
    assert sold[1][0] == 50
    assert sold[1][3] <= 30  # 晚批次持股<30天


def test_stock_distribution_quantity_and_cost():
    """每10股送2股：数量×1.2，成本÷1.2（总价值不变）。"""
    qty, cost = apply_stock_distribution(1000, 20.0, 0.2, 0.0)
    assert qty == 1200
    assert cost == pytest.approx(20.0 / 1.2, abs=0.001)
    # 总价值不变
    assert qty * cost == pytest.approx(1000 * 20.0, abs=0.01)


def test_no_value_jump_from_distribution():
    """送转前后总权益不跳变。"""
    old_value = 1000 * 20.0
    qty, cost = apply_stock_distribution(1000, 20.0, 0.5, 0.0)  # 10送5
    new_value = qty * cost
    assert new_value == pytest.approx(old_value, abs=0.01)


def test_weighted_cost_after_multiple_lots():
    """加仓后加权平均成本。"""
    tracker = PositionLotTracker()
    tracker.add_lot(100, "2024-01-01", 20.0)
    tracker.add_lot(100, "2024-02-01", 22.0)
    assert tracker.weighted_cost() == pytest.approx(21.0)


def test_sell_fifo_empty():
    tracker = PositionLotTracker()
    sold = tracker.sell_fifo(100, "2024-01-01")
    assert sold == []
