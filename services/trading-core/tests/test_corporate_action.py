"""企业行动账户模型确定性测试：分红、红利税、FIFO、送转。"""
import pytest

from ashare_agent.portfolio.corporate_action import (
    dividend_tax_rate, compute_cash_dividend_before_tax, compute_dividend_tax_on_sale,
    apply_stock_distribution, PositionLotTracker,
)


def test_cash_dividend_before_tax_full():
    """派息日记税前现金（全额，不提前扣税）。"""
    before = compute_cash_dividend_before_tax(1000, 0.5)
    assert before == pytest.approx(500.0)


def test_tax_rate_20_percent():
    """持股20天卖出 → 20%税。"""
    assert dividend_tax_rate(20) == 0.20
    tax, after = compute_dividend_tax_on_sale(500.0, 20)
    assert tax == pytest.approx(100.0)
    assert after == pytest.approx(400.0)


def test_tax_rate_10_percent():
    """持股40天卖出 → 10%税。"""
    assert dividend_tax_rate(40) == 0.10
    tax, after = compute_dividend_tax_on_sale(500.0, 40)
    assert tax == pytest.approx(50.0)
    assert after == pytest.approx(450.0)


def test_tax_rate_over_one_year_free():
    """持股超1年卖出 → 免税。"""
    assert dividend_tax_rate(400) == 0.0
    tax, after = compute_dividend_tax_on_sale(500.0, 400)
    assert tax == pytest.approx(0.0)
    assert after == pytest.approx(500.0)


def test_no_tax_until_sale():
    """派息后继续持有，不提前扣税（跨年未卖出不扣税）。"""
    before = compute_cash_dividend_before_tax(1000, 0.5)
    assert before == pytest.approx(500.0)
    # 未卖出，不调用扣税函数 → 税为0，现金保持税前
    # 只有卖出时才 compute_dividend_tax_on_sale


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
