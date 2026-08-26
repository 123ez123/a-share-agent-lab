# 验收测试矩阵 (test-matrix.md)

> 状态说明：PASS=实际运行通过有证据 / FAIL=已实现但结果错误 / BLOCKED=环境阻塞 / NOT IMPLEMENTED=实际不存在 / NOT APPLICABLE=不属于当前阶段

| # | 验收目标 | 状态 | 执行方式 | 实际结果 | 证据路径 | 失败原因 | 建议修复 |
|---|---|---|---|---|---|---|---|
| 1 | 真实历史数据下载 | PASS | Baostock 真实连接 | 1454 bar 真实落库 | data-verification.md | — | — |
| 2 | 数据完整性（无污染） | **FAIL** | SQLite 查询 | 4 symbol 混入 1e16~1e102 天文价格 | data-verification.md §三 | MockDataProvider 价格公式指数爆炸 + startup 无条件 seed 污染 | 修复 Mock 公式；分离 mock/真实数据库；去掉无条件 seed |
| 3 | 历史盲测 | PASS | API 实测 | 随机选股/时间、隐藏、120预热、可复现 | end-to-end-report.md §一 | — | — |
| 4 | 未来数据隔离 | PASS | 单测+代码审计 | 指标只读可见数据，篡改未来不影响观察 | end-to-end-report.md §二 | — | 复权因子需分离（qfq 锚定最新除权） |
| 5 | 技术指标 | PASS | 代码审计 | 全本地确定性计算 | end-to-end-report.md §三 | — | 预热不足提示可优化 |
| 6 | 真实 LLM 接入 | **FAIL** | 代码审计 | 服务端硬编码 MockLLMProvider，未读环境变量 | llm-verification.md | Provider 类存在但未接线 | server 按 LLM_PROVIDER 选择 provider |
| 7 | MockLLM | PASS | 实测 | 无 Key 可运行、确定性、页面标注 Mock | llm-verification.md §二 | — | — |
| 8 | 个人交易方法 | **部分** | 文件审计 | 主文件存在，但 4 个 references 缺失 | end-to-end-report.md §五 | market-regime/position-sizing/prohibited-actions/iteration-policy 缺失 | 补齐 references 文件 |
| 9 | Agent 决策链路 | PASS | API 实测 | 技术→意图→风控→撮合链路打通 | end-to-end-report.md §四 | — | — |
| 10 | TradeIntent Schema 校验 | **FAIL** | 异常输入实测 | 仓位>100% 返回 500；缺 reason/rule_id 静默通过 | end-to-end-report.md §四 | 无独立 JSON Schema 校验层 | 增加 schema 校验 + 非法拒绝 |
| 11 | 硬风控 | 部分 | 单测+实测 | 主要规则拦截；总仓位/重复订单/频率未实现 | end-to-end-report.md §七 | 三类规则缺失 | 补 total position/dup/frequency |
| 12 | A股模拟成交 | 部分 | 单测 | T+1/整手/涨跌停/费用正确；限价/部分成交/撤单/滑点缺失 | end-to-end-report.md §六 | 撮合简化为按 open 全量成交 | 实现限价撮合/部分成交/撤单/滑点 |
| 13 | WebSocket | PASS | 浏览器自动化 | 连接成功，事件驱动状态，日志去重 | 本轮 Playwright 验证 | — | sequence 缺口补取未实现 |
| 14 | 前端状态来自后端 | PASS | 浏览器自动化 | 账户/策略/日志/训练轮数均来自 API | 本轮验证 | — | — |
| 15 | 训练样本持久化 | **FAIL** | 代码审计 | human/agent_actions 仅内存，重启丢失 | end-to-end-report.md §八 | 无持久化层 | 实现样本落库 |
| 16 | MemoryReview 调用 | **FAIL** | 代码审计 | memory_agent 从未被调用 | end-to-end-report.md §八 | 未接线 | 复盘端点调用 review_episode |
| 17 | 候选版本生成 | PASS | 代码审计 | create_candidate 可用 | iteration-report.md | — | — |
| 18 | 版本差异 diff | **FAIL** | 代码审计 | 无 diff 计算 | iteration-report.md §一 | 未实现 | 增加 active vs candidate diff |
| 19 | 验证集比较 | **NOT IMPLEMENTED** | 代码审计 | validate_candidate 返回硬编码假值 | iteration-report.md §一 | 无真实回测 | 实现真实样本外回测 |
| 20 | 用户批准门 | PASS | 代码审计 | approve/reject 正确切换 active | iteration-report.md §四 | — | 补审计日志 |
| 21 | 重启恢复 | 部分 | 代码审计 | 策略/行情持久化；账户/持仓/日志/样本丢失 | end-to-end-report.md §九 | 内存态过多 | 账户/样本/日志落库 |
| 22 | 真实交易关闭 | PASS | 代码审计+实测 | 无 QMT 连接、无真实报单 | security-report.md | — | — |
| 23 | 敏感配置隔离 | 部分 | 文件审计 | 无硬编码 Key；缺 .env.example/.gitignore | security-report.md §三 | 配置文件缺失 | 补 .env.example/.gitignore |
| 24 | 迭代有效性证明 | **NOT IMPLEMENTED** | 代码审计 | 无真实回测，无法证明 | iteration-report.md §三 | 未实现 | 需真实回测引擎 |

## 现有测试运行结果

| 命令 | 结果 |
|---|---|
| `pytest tests/ -q` | 6 passed, 0 failed, 退出码 0 |
| `vite build` | 成功（仅 chunk 体积提示） |
| 前端 Playwright 端到端 | 通过（canvas 渲染、空状态、真实事件、风控拦截） |
