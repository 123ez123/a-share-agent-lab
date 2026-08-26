# 缺陷修复与真实闭环实现报告 (fix-report.md)

修复完成时间：2026-08-26

本文档记录每个原 FAIL 项对应的修复文件、修复前后对比与验收证据。

---

## 一、P0 修复

### 1. 数据污染（原 FAIL → PASS）

| 项 | 修复前 | 修复后 |
|---|---|---|
| Mock 价格指数爆炸 | MockDataProvider 价格 1e16~1e102 | 有界随机游走，日收益 ±2%，价格恒正有限 |
| startup 无条件 seed | startup_event 无条件 INSERT OR REPLACE 污染真实数据 | startup_event 为空操作，不生成/覆盖行情 |
| 数据库污染 | 4 symbol 混入 1894 根天文价格 bar | 污染行 0 |
| seed=99 抽到污染 | 1e27~1e102 | 1385~1896（真实茅台） |

**修复文件**：
- [provider.py](services/trading-core/ashare_agent/datafeeds/provider.py) — MockDataProvider 有界随机游走、`validate_bars` 完整性校验、数据库分离（market.db/demo_mock.db）、数据源标记
- [server.py](services/trading-core/ashare_agent/api/server.py) — startup_event 置空、download 按数据源分库
- [engine.py](services/trading-core/ashare_agent/replay/engine.py) — 移除 mock fallback，只读生产源

**证据**：`data/market.db` 污染行 0，source 全部 BAOSTOCK，600519 价格 1179~2227（真实）。

### 2. 训练样本持久化（原 FAIL → PASS）

**修复文件**：[repository.py](services/trading-core/ashare_agent/storage/repository.py) — 新增 TrainingRepository，建表 episodes/decisions/agent_reviews/training_events/model_calls。

**验证**：重启后 episodes(6 条)、decisions(human BUY + agent HOLD)、reviews(1 条) 均持久化。training_rounds 来自 `repo.count_episodes()`。

### 3. MemoryReviewAgent 接线（原 FAIL → PASS）

**修复文件**：[server.py](services/trading-core/ashare_agent/api/server.py) — 新增 `_settle_episode`，在 episode 结束时：结算账户 → 汇总决策 → 调用 `memory_agent.review_episode` → 持久化 review → 生成候选（不自动激活）。

**证据**：结束 episode 后 `/api/reviews` 返回 1 条持久化复盘，confidence=60。

---

## 二、P1 修复

### 4. 硬编码假指标（原 FAIL → PASS）

**修复文件**：
- [backtest.py](services/trading-core/ashare_agent/strategy/backtest.py) — 新增真实回测引擎，从 equity curve 计算收益/回撤/Sharpe/Sortino/Calmar/胜率/盈亏比/Profit Factor/换手率
- [manager.py](services/trading-core/ashare_agent/strategy/manager.py) — 删除硬编码，validate_candidate 调真实回测；纯文本规则返回 REQUIRES_HUMAN_LABELING

**验证**：
- 候选 V1.2 真实回测：excess=40.13%, sharpe=-0.95, trades=6（真实计算）
- active V1.0 真实回测：excess=24.41%, sharpe=-1.27, trades=13
- 纯文本候选返回 REQUIRES_HUMAN_LABELING，无假收益
- baseline validation_metrics=None（删除旧假指标 `sharpe:1.45`）

### 5. LLMProvider 工厂（原 FAIL → PASS）

**修复文件**：[llm.py](services/trading-core/ashare_agent/agents/llm.py) — `create_llm_provider` 工厂，按 LLM_PROVIDER 选择 mock/anthropic/openai_compatible；新增 AnthropicProvider。

**验证**：工厂测试通过（mock/anthropic 缺 key 报错/unknown 报错）。真实模型调用 BLOCKED（无 Key），代码与工厂完成。

### 6. TradeIntent 严格 Schema 校验（原 FAIL → PASS）

**修复文件**：[models.py](services/trading-core/ashare_agent/schemas/models.py) — TradeIntent `model_validator`：BUY/SELL 必须有 reason+rule_ids，LIMIT 必须有 limit_price，position_pct 0~1，禁止未知字段。

**验证**：仓位>100% → 422、非法 action → 422、缺 reason → 422、LIMIT 无价 → 422、未知字段 → 422。

---

## 三、P2 修复

### 7. 限价撮合/部分成交/撤单/滑点（原 FAIL → PASS）

**修复文件**：[broker.py](services/trading-core/ashare_agent/brokers/broker.py) — `_match_price` 限价触价规则、滑点(bps)、参与率部分成交、`cancel_order` 撤单、未触价挂单(ACCEPTED)。

**验证**：回归测试通过（限价未触价不成交、触价成交、部分成交、撤单）。

### 8. 硬风控补齐（原 FAIL → PASS）

**修复文件**：[gate.py](services/trading-core/ashare_agent/risk/gate.py) — 新增总仓位(PS02)、重复订单(RK06)、订单频率(RK07)、数据完整性锁(RK09)、无下一根K线(RK10)。

**验证**：回归测试通过（总仓位/重复订单/频率限制均拦截）。

---

## 四、工程文件

- [.env.example](.env.example) — 变量名+安全示例，无真实 Key
- [.gitignore](.gitignore) — 忽略 .env/数据库/隔离数据/日志/缓存/venv/node_modules/upstream
- Git 初始化 + 初始 commit（无敏感文件）
- [docs/UPSTREAM.md](docs/UPSTREAM.md) — 上游项目/许可证/commit hash 记录
- Skill references 补齐（6 个）+ examples（3 个）

---

## 五、验收运行结果

| 项 | 结果 |
|---|---|
| pytest（原有 6 + 回归 23） | 29 passed, 0 failed |
| 前端 vite build | 通过 |
| 前端 eslint（改动文件） | 0 error |
| 数据污染行 | 0 |
| seed=99 抽到污染 | 否（真实价格） |
| 重启不覆盖真实数据 | 是（saved=2, corrupt=0） |
| episode/decision/review 持久化 | 是 |
| MemoryReviewAgent 调用 | 是（review 入库） |
| 非法 TradeIntent | 422 |
| 硬风控拒绝 | RK00 拦截 + RISK_REJECTED 事件 |
| 真实回测 | 是（非硬编码） |
| 批准门 | 批准前 active=V1.0，批准后 V1.2 |
| 真实交易关闭 | 是（QMT disabled） |
