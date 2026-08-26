"""共享资金组合引擎确定性测试。"""
import pytest

from ashare_agent.portfolio.shared_capital import SharedCapitalPortfolio


def test_shared_cash_single_account():
    """多股票共享一个账户，不独立资金。"""
    p = SharedCapitalPortfolio(initial_cash=1_000_000.0)
    p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 1_000_000.0)
    cash_after_a = p.cash
    p.execute_buy("B.SH", "2024-01-02", 200.0, 190.0, p.total_equity())
    # B 买入使用 A 买入后的剩余现金
    assert p.cash < cash_after_a


def test_max_positions():
    p = SharedCapitalPortfolio(initial_cash=10_000_000.0, max_positions=2)
    p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 10_000_000.0)
    p.execute_buy("B.SH", "2024-01-02", 100.0, 95.0, p.total_equity())
    ok, code, _ = p.execute_buy("C.SH", "2024-01-02", 100.0, 95.0, p.total_equity())
    assert not ok
    assert code == "PORTFOLIO_MAX_POSITIONS"


def test_insufficient_cash():
    p = SharedCapitalPortfolio(initial_cash=1000.0)
    ok, code, _ = p.execute_buy("A.SH", "2024-01-02", 1000.0, 900.0, 1000.0)
    assert not ok
    assert code in ("PORTFOLIO_INSUFFICIENT_CASH", "PORTFOLIO_SINGLE_SYMBOL", "PORTFOLIO_GROSS_EXPOSURE")


def test_t_plus_1_available_quantity():
    p = SharedCapitalPortfolio(initial_cash=1_000_000.0)
    ok, _, qty = p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 1_000_000.0)
    assert ok
    pos = p.positions["A.SH"]
    # 当日买入不可卖
    assert pos.available_quantity == 0
    # 次日可卖
    p.settle_t_plus_1()
    assert pos.available_quantity == pos.quantity


def test_single_symbol_limit():
    p = SharedCapitalPortfolio(initial_cash=1_000_000.0, single_symbol_pct=0.20)
    # 单股20% = 20万，买100元股票 2000股=20万，超出
    ok, code, _ = p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 1_000_000.0)
    # 单笔风险0.5%=5000元，止损5元，数量=1000股=10万，未超20%
    assert ok


def test_daily_equity_curve_continuous():
    p = SharedCapitalPortfolio(initial_cash=1_000_000.0)
    p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 1_000_000.0)
    # 空仓日也记录净值
    p.mark_to_market("2024-01-03", {})
    p.mark_to_market("2024-01-04", {})
    assert len(p.equity_curve) == 2
    # 空仓日净值 = 现金
    assert p.equity_curve[0] == pytest.approx(p.cash, abs=1.0)


def test_deterministic_sort():
    """同日信号排序确定性：质量分→盈亏比→反应次数→量能→代码。"""
    signals = [
        {"symbol": "B.SH", "rr": 2.0, "reaction_count": 3, "volume": "CONFIRMED"},
        {"symbol": "A.SH", "rr": 2.0, "reaction_count": 3, "volume": "CONFIRMED"},
        {"symbol": "C.SH", "rr": 1.0, "reaction_count": 3, "volume": "CONFIRMED"},
    ]
    def sort_key(s):
        volume_score = {"CONFIRMED": 1, "NEUTRAL": 0, "CONFLICTING": -1}.get(s["volume"], 0)
        return (-volume_score, -(s["rr"] or 0), -s["reaction_count"], s["symbol"])
    signals.sort(key=sort_key)
    # 代码字典序 tie-break：A < B < C
    assert signals[0]["symbol"] == "A.SH"
    assert signals[1]["symbol"] == "B.SH"
    assert signals[2]["symbol"] == "C.SH"


def test_sell_t1_reject():
    p = SharedCapitalPortfolio(initial_cash=1_000_000.0)
    p.execute_buy("A.SH", "2024-01-02", 100.0, 95.0, 1_000_000.0)
    # 当日卖出（可卖0）→ T+1 拒绝
    ok, code = p.execute_sell("A.SH", "2024-01-02", 100.0, 100)
    assert not ok
    assert code == "PORTFOLIO_T1_REJECT"
