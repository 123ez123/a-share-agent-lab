# 策略版本对账报告 (strategy-version-reconciliation.md)

日期：2026-08-27

## 一、逐字段对照表

| 字段 | 数据库记录 | 代码 | 参数 YAML | 结论 |
|---|---|---|---|---|
| 版本名 | PRICE_ACTION_V0_1 (tag V0.1-PA) | docstring 写 V0_1 | 有 V0.1 和 V0.2 两个文件 | **命名不一致** |
| 结构止损 | — | 已实现 `_compute_invalidation` 按 Setup 类型 | V0.2 有 `stop.type=STRUCTURE_INVALIDATION` | = V0.2 |
| 结构风险仓位 | — | 已实现 risk_budget/(entry-stop) | V0.2 有 `account_risk_per_trade=0.005` | = V0.2 |
| stop_buffer_pct | — | 默认 0.005 | V0.2 yaml = 0.005 | = V0.2 |
| account_risk_per_trade | — | 默认 0.005 | V0.2 yaml = 0.005 | = V0.2 |
| 完整状态机 | — | 已实现 FLAT/PENDING/LONG_T1/LONG_AVAILABLE/CLOSED | — | = V0.2 |
| MFE/MAE | — | 已实现 | — | = V0.2 |
| 订单漏斗 | — | 已实现 | — | = V0.2 |

## 二、结论

**代码功能 = PRICE_ACTION_V0_2**（结构止损、结构风险仓位、完整持仓状态机、MFE/MAE、订单漏斗、参数 0.005/0.005）。

**命名滞后**：数据库 active 名称仍是 `PRICE_ACTION_V0_1`（tag V0.1-PA），代码 docstring 写 V0_1，但功能已升级到 V0.2。

历史 1281 笔交易由当前代码（= V0.2 功能）产生。

## 三、冻结快照

创建不可变验证快照 `PRICE_ACTION_V0_2_FROZEN`：

| 项 | 值 |
|---|---|
| 策略规则文件哈希 | `af779427...861bc2` (price_action_rules.py) |
| 参数 YAML 哈希 | `52275c3e...99375` (price-action-v0.2-book-base.yaml) |
| agent.py 哈希 | `cb2e9cfa...dea7` |
| backtest_engine.py 哈希 | `b3c4d5ea...2726` |
| Git commit | `0835e76` |
| 股票池哈希 | `b9f4195b...8d3c7` (102 只) |
| 费用 | 佣金 0.0003 / 最低 5 / 印花税 0.0005 / 过户费 0.00001 |
| 滑点 | 2 bps |
| 单笔风险 | 0.5% (PROVISIONAL) |
| stop_buffer | 0.5% (PROVISIONAL) |
| 复权实现 | 点时间动态复权 adj(t)/adj(T) |
| 回测引擎 | backtest_engine.py (连续状态机) |

## 四、判定

版本歧义已澄清：**被验证版本 = 代码实现的 V0.2 功能**（命名 V0.1-PA 是历史遗留）。不标记 BLOCKED_STRATEGY_VERSION_AMBIGUOUS，因为代码功能可唯一确定 = V0.2。
