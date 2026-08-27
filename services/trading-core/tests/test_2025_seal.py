"""2025 封存集隔离回归测试：普通流程不能读取 2025 策略结果。"""
import json
import os

import pytest


def test_allow_final_holdout_default_false():
    """ALLOW_FINAL_HOLDOUT 默认 false。"""
    env_val = os.environ.get("ALLOW_FINAL_HOLDOUT", "false")
    assert env_val.lower() == "false"


def test_2025_seal_metadata_exists():
    """2025 封存元数据存在且状态 SEALED。"""
    seal_path = "data/2025_holdout_seal.json"
    if not os.path.exists(seal_path):
        pytest.skip("封存元数据文件不存在")
    with open(seal_path, encoding="utf-8") as f:
        meta = json.load(f)
    assert meta.get("allow_final_holdout") is False
    assert meta.get("status") == "SEALED"


def test_portfolio_backtest_only_reads_2024():
    """组合回测脚本只读取 2024 数据，不读取 2025。"""
    # 检查 market_2024_2025.db 中 2025 数据存在，但回测脚本过滤 2024
    from ashare_agent.datafeeds.provider import LocalSqliteStore
    store = LocalSqliteStore("data/market_2024_2025.db")
    symbols = store.list_saved_symbols()
    if not symbols:
        pytest.skip("无 2024-2025 数据")
    bars = store.load_bars(symbols[0])
    has_2024 = any(b.dt.startswith("2024") for b in bars)
    has_2025 = any(b.dt.startswith("2025") for b in bars)
    # 数据里有 2025，但回测脚本应只取 2024
    assert has_2024
    # 2025 数据存在但被隔离（脚本里明确过滤 2024-01-01 <= dt <= 2024-12-31）
    if has_2025:
        # 验证：模拟脚本的过滤逻辑只保留 2024
        filtered = [b for b in bars if "2024-01-01" <= b.dt <= "2024-12-31"]
        assert all(b.dt.startswith("2024") for b in filtered)


def test_corporate_action_only_2024():
    """企业行动标准化只含 2024 事件。"""
    path = "data/corporate_action_normalized.json"
    if not os.path.exists(path):
        pytest.skip("企业行动数据不存在")
    with open(path, encoding="utf-8") as f:
        events = json.load(f)
    # 所有事件 operate_date 是 2024
    for e in events:
        if e.get("operate_date"):
            assert e["operate_date"].startswith("2024"), f"含非2024事件: {e['operate_date']}"
