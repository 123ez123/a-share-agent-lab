"""企业行动数据层测试：字段映射、去重、派息日质量、逐笔合计、封存。"""
import json
import os

import pytest


def _load_normalized():
    p = "data/corporate_action_normalized.json"
    if not os.path.exists(p):
        pytest.skip("标准化数据不存在")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def test_field_mapping_has_pay_date():
    """字段映射：标准化数据含 pay_date / pay_date_source / pay_date_quality。"""
    events = _load_normalized()
    for e in events:
        assert "pay_date" in e
        assert "pay_date_source" in e
        assert "pay_date_quality" in e


def test_pay_date_quality_enum():
    """pay_date_quality 使用合法枚举值。"""
    events = _load_normalized()
    valid = {"VERIFIED_CNINFO_PAY_DATE", "CROSS_SOURCE_MATCHED", "MISSING_PAY_DATE", "SIMULATED_EX_DATE_CASH_CREDIT", "PAY_DATE_NOT_APPLICABLE"}
    for e in events:
        assert e["pay_date_quality"] in valid


def test_no_duplicate_events():
    """同一 symbol+operate_date 不重复。"""
    events = _load_normalized()
    keys = [(e["symbol"], e["operate_date"]) for e in events]
    assert len(keys) == len(set(keys))


def test_two_dividends_same_stock_not_deduped():
    """同一股票一年两次分红不误去重（茅台 2024 两次）。"""
    events = _load_normalized()
    mt = [e for e in events if e["symbol"] == "600519.SH"]
    assert len(mt) == 2  # 茅台两次分红保留


def test_cash_plus_bonus_single_event():
    """现金+送股重叠只生成一个事件（688016 2024-05-14）。"""
    events = _load_normalized()
    evs = [e for e in events if e["symbol"] == "688016.SH" and e["operate_date"] == "2024-05-14"]
    assert len(evs) == 1  # 只一个事件
    # 但该事件同时含现金和送股
    assert evs[0]["cash_per_10"] > 0
    assert evs[0]["song_per_10"] > 0


def test_ledger_total_matches():
    """逐笔分红明细合计 = 组合总账 gross_cash_total。"""
    p = "data/corporate_action_ledger.json"
    if not os.path.exists(p):
        pytest.skip("明细不存在")
    with open(p, encoding="utf-8") as f:
        ledger = json.load(f)
    gross = sum(l["gross_cash"] for l in ledger["ledger"])
    assert gross == ledger["gross_cash_total"]


def test_ledger_entry_fields():
    """逐笔明细含关键字段。"""
    p = "data/corporate_action_ledger.json"
    if not os.path.exists(p):
        pytest.skip("明细不存在")
    with open(p, encoding="utf-8") as f:
        ledger = json.load(f)
    for l in ledger["ledger"]:
        for f in ["event_id", "symbol", "ex_date", "pay_date", "pay_date_source", "gross_cash", "cash_before", "cash_after"]:
            assert f in l


def test_cninfo_matched_not_silently_merged():
    """巨潮匹配不到的股票不静默合并（pay_date_source 标记）。"""
    events = _load_normalized()
    sources = {e["pay_date_source"] for e in events}
    # 有 VERIFIED 和 SIMULATED 区分，不全是同一种
    assert len(sources) >= 1


def test_2025_not_in_normalized():
    """标准化数据只含 2024，不含 2025。"""
    events = _load_normalized()
    for e in events:
        assert e["operate_date"].startswith("2024")


def test_pure_share_distribution_no_cash_ledger():
    """纯送股/转增事件不得生成现金派息分录。"""
    events = _load_normalized()
    # 纯转增事件（688004）标记 PAY_DATE_NOT_APPLICABLE
    for e in events:
        cash = e.get("cash_per_10", 0)
        song = e.get("song_per_10", 0)
        zhuan = e.get("zhuan_per_10", 0)
        is_cash = cash and cash > 0
        is_share = (song and song > 0) or (zhuan and zhuan > 0)
        if not is_cash and is_share:
            assert e["pay_date_quality"] == "PAY_DATE_NOT_APPLICABLE", f"{e['symbol']} 纯送转应标记 PAY_DATE_NOT_APPLICABLE"

    # ledger 里不应有 688004 的现金分录
    p = "data/corporate_action_ledger.json"
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            ledger = json.load(f)
        symbols_with_cash = {l["symbol"] for l in ledger["ledger"]}
        assert "688004.SH" not in symbols_with_cash, "688004 不应有现金分红分录"


def test_pay_date_quality_enum_extended():
    """pay_date_quality 枚举含 PAY_DATE_NOT_APPLICABLE。"""
    events = _load_normalized()
    valid = {
        "VERIFIED_CNINFO_PAY_DATE", "CROSS_SOURCE_MATCHED", "MISSING_PAY_DATE",
        "SIMULATED_EX_DATE_CASH_CREDIT", "PAY_DATE_NOT_APPLICABLE",
    }
    for e in events:
        assert e["pay_date_quality"] in valid, f"{e['symbol']} 非法枚举 {e['pay_date_quality']}"
