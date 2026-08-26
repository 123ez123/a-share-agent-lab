# 端到端流程验收报告 (end-to-end-report.md)

## 一、历史盲测回放

| 验证项 | 结果 | 证据 |
|---|---|---|
| 随机选择股票 | 是（`random.choice(saved_symbols)`） | engine.py |
| 随机选择历史时间 | 是（`random.randint` 选起始 index） | engine.py |
| UI 隐藏股票名称/代码/日期 | 是（返回 `MASKED`，K线用 `step_index` 而非日期） | server.py |
| 至少 120 根预热 | 是（默认 warmup_len=120） | engine.py |
| 下一根只增 1 根 / 前进5根增5根 | 是（step 参数） | server.py |
| 暂停后不继续 | 部分（后端无 autoplay 接口，暂停仅前端停止 interval） | — |
| 相同种子产生相同股票和时间 | **PASS**（实测同 seed 两次 close 序列完全一致，异 seed 不同） | 实测 |
| 结束后揭晓 | 是（reveal 返回 symbol/name/date） | server.py |
| 刷新页面训练局不丢失 | 是（内存持有，刷新前端不丢） | — |

### 可复现性实测

```text
seed=42 两次启动 → close 序列一致: True
seed=42 vs seed=99 → close 序列不同: True
```

## 二、未来数据泄漏隔离（最高优先级）

| 验证项 | 结果 | 证据 |
|---|---|---|
| 指标只使用当前及以前数据 | **PASS** | indicators.py 只用 `bars[:idx+1]` |
| 修改未来 K 线后当前观察不变 | **PASS** | 现有测试 `test_indicator_no_future_leakage` 通过 |
| MA5/10/20/60 一致 | PASS | 同上 |
| 使用未来股票名称 | 否（名称来自静态 instruments 表，非未来） | — |
| 使用未来 ST 状态 | 否（ST 来自当前 bar） | BarData.is_st |
| 使用未来复权因子 | **存疑**（Baostock 用 qfq 前复权，复权因子基于全局历史，可能含未来除权信息） | provider.py 默认 qfq |
| 使用回放时点后财报/公告 | 否（未接入） | — |
| 使用完整历史最终涨幅作为特征 | 否（未实现该特征） | — |
| 从测试结果反推标签 | 否（未实现） | — |

### 结论

**核心未来泄漏隔离 PASS**（确定性指标层正确）。但存在一个潜在风险：**qfq 前复权价格本身以"最新除权"为锚**，理论上属于未来信息泄漏。原始价格（不复权）才应用于委托/成交，qfq 用于技术分析需谨慎。当前 `BaostockProvider.download_bars` 默认 `adjust="qfq"`，且原始价格与复权价格未分离存储，此项标记为 **潜在泄漏风险**。

## 三、技术指标（PASS）

| 指标 | 是否本地确定性计算 | 是否人工核对 |
|---|---|---|
| MA5/10/20/60 | 是（numpy mean） | 逻辑正确 |
| 成交量均线 | 是 | 逻辑正确 |
| 涨跌幅 | 是 | 逻辑正确 |
| 振幅 | 是 | 逻辑正确 |
| 当前持仓盈亏 | 是（broker 更新） | 逻辑正确 |
| 最大有利/不利波动 MFE/MAE | 是（broker.update_market_price） | 逻辑正确 |

- 未让 LLM 计算均线 ✓
- 不读未来数据 ✓
- 预热不足正确提示：**部分**（预热不足仅返回 null，无明确提示文案）

## 四、Agent 决策链路

实测 `/api/decisions/agent` 返回完整链路（技术分析→交易意图→风控复核→风控闸门），事件流产生 `TECHNICAL_ANALYSIS → GENERATING_INTENT → RISK_REVIEW → ORDER_FILLED/RISK_REJECTED`。

TradeIntent 字段完整（action/position_pct/order_type/confidence/reason/method_rule_ids）。

### 异常输入处理

| 异常输入 | 期望 | 实际 | 结果 |
|---|---|---|---|
| 非法 action | 拒绝 | 返回 422 enum 校验错误 | PASS |
| 仓位 > 100% | 拒绝 | **返回 500 Internal Server Error** | **FAIL** |
| 缺少 reason | 拒绝 | Pydantic 默认 `[]`，静默通过 | **FAIL** |
| 缺少规则 ID | 拒绝 | 默认 `["MR01"]`，静默通过 | **FAIL** |
| 非法价格 | 拒绝 | 未校验 | **FAIL** |
| LLM 非 JSON | 拒绝 | Mock 保证 JSON；真实路径有 fallback 正则提取 | 部分 |
| LLM 超时 | 拒绝 | 无重试，超时抛异常 | 部分 |

### 关键缺口

`TraderAgent.decide` 将 LLM 输出直接 `pj.get(...)` 构造 TradeIntent，**缺少独立的 JSON Schema 校验层**（规格要求的 `TradeIntent → JSON Schema 校验 → 硬风控` 链路中，Schema 校验这一步缺失）。非法字段被默认值静默吞掉。

## 五、个人交易方法是否生效

| 验证项 | 结果 |
|---|---|
| SKILL.md 存在 | 是 |
| 入场/离场/风控/禁止文件存在 | **部分**（entry-rules/exit-rules/risk-rules 存在，但 market-regime/position-sizing/prohibited-actions/iteration-policy **缺失**） |
| active 方法版本明确 | 是（V1.0 DEMO_BASELINE_STRATEGY） |
| Agent 实际读取规则 | 是（`decide` 传入 `active_strat.rules`） |
| TradeIntent 引用真实规则 ID | 是（method_rule_ids） |
| 改非 active 候选后行为不变 | 未直接验证（但 approve 门存在） |
| 批准后读取新规则 | 是（`get_active_strategy`） |
| Demo 未冒充用户方法 | 是（name 含 DEMO_BASELINE，description 明确"不代表用户真实交易方法"） |
| UNCONFIGURED 不被 AI 补写 | 未验证（无 UNCONFIGURED 标记机制） |

## 六、A股模拟成交

| 验证项 | 结果 | 证据 |
|---|---|---|
| 100 股整数倍 | PASS | 现有测试通过 |
| 资金不足拒单 | PASS | 现有测试通过 |
| 当日买入不能卖（T+1） | PASS | 现有测试通过 |
| 次日可卖 | PASS | 现有测试通过 |
| 下一根撮合 | PASS | broker 用 next_bar.open |
| 停牌不能成交 | 部分（有 is_suspended 检查） | gate.py |
| 涨停买入不默认成交 | PASS | 现有测试通过 |
| 跌停卖出不默认成交 | PASS | gate.py 有检查 |
| 限价未触及不能成交 | **FAIL**（未实现限价撮合，order_type=LIMIT 但始终按 open 价成交） | broker.py |
| 部分成交 | **FAIL**（未实现） | broker.py |
| 撤单 | **FAIL**（无 cancel 接口） | broker.py |
| 手续费 | PASS（佣金+过户费+印花税） | broker.py |
| 最低佣金 | PASS（max(comm, 5)） | broker.py |
| 印花税方向 | PASS（仅卖出收） | broker.py |
| 滑点 | **FAIL**（slippage_ticks 定义但未应用） | gate.py/broker.py |
| 成交后资金/持仓更新 | PASS | broker.py |
| 订单/成交/持仓一致 | PASS | broker.py |

### "看完收盘价又按收盘价成交"检查

当前逻辑：决策在 `current_bar`，成交在 `next_bar.open`。**PASS**（不存在收盘价自我成交）。但 `submit_human_decision` 用 `current_bar.close` 作为 `next_bar_open` 的 fallback（`next_raw = peek_next_raw_bar()` 返回 None 时），边缘情况可能用当日收盘价成交。

## 七、硬风控

| 非法交易 | 是否拦截 | 规则 ID |
|---|---|---|
| 单票仓位超限 | 是 | PS01 |
| 总仓位超限 | **否（未实现）** | — |
| 可用资金不足 | 是 | RK02 |
| 无可卖持仓 | 是 | RK03 |
| T+1 违规 | 是 | RK03 |
| 停牌 | 是 | PA01 |
| 涨跌停不可成交 | 是 | RK04 |
| 重复订单 | **否（未实现）** | — |
| 订单频率超限 | **否（未实现）** | — |
| 最大回撤触发 | 是 | RK05 |
| 紧急停止 | 是（实测拦截 RK00） | RK00 |

风控为确定性代码 ✓（不依赖 LLM 同意）。

### 缺项

- 总仓位限制、重复订单检测、订单频率限制**未实现**。
- 风控拒绝事件会通过 WebSocket 推送（实测 `RISK_REJECTED` 事件），但**日志不落库**（仅内存 EventBus），刷新后拒绝记录丢失。

## 八、训练样本与记忆（FAIL）

| 验证项 | 结果 |
|---|---|
| episode_id / 种子 / 观察输入 / 双方动作 / 理由 / 规则 ID / 风控结果 / 成交结果 / 后续收益 / MFE / MAE / 数据版本 / 模型版本 / 策略版本 / Token / 时间戳 持久化 | **FAIL**：`human_actions` 和 `agent_actions` 为内存 list，从未写入磁盘 |
| 重启后可查询该局 | **FAIL** |
| MemoryReviewAgent 实际读取记录 | **FAIL**：`memory_agent` 在 server.py 中被实例化但**从未被调用**（无 `memory_agent.review_episode(...)` 调用点） |

## 九、重启恢复（部分）

| 项 | 结果 |
|---|---|
| 策略版本 | 持久化（JSON 文件）✓ |
| 行情数据 | 持久化（SQLite）✓（但被 Mock 污染） |
| 账户/持仓/订单/成交 | **FAIL**（内存，重启清零） |
| 训练样本 | **FAIL**（内存） |
| 日志/事件 | **FAIL**（内存 EventBus） |
