# 验收测试矩阵（修复后）(test-matrix.md)

> 状态说明：PASS=实际运行通过有证据 / FAIL=已实现但结果错误 / BLOCKED=环境阻塞 / NOT IMPLEMENTED=实际不存在 / NOT APPLICABLE=不属于当前阶段

## 修复后状态

| # | 验收目标 | 修复前 | 修复后 | 证据 |
|---|---|---|---|---|
| 1 | 真实历史数据下载 | PASS | PASS | Baostock 1454 根落库 |
| 2 | 数据完整性（无污染） | FAIL | **PASS** | 污染行 0，source=BAOSTOCK |
| 3 | 历史盲测 | PASS | PASS | 随机/隐藏/120预热/可复现 |
| 4 | 未来数据隔离 | PASS | PASS | 指标只读可见数据 |
| 5 | 技术指标 | PASS | PASS | 本地确定性计算 |
| 6 | 真实 LLM 接入 | FAIL | **BLOCKED** | 工厂完成，无 Key 未跑真实请求 |
| 7 | MockLLM | PASS | PASS | 确定性、标注 Mock |
| 8 | 个人交易方法 | 部分 | 部分 | references 补齐，UNCONFIGURED |
| 9 | Agent 决策链路 | PASS | PASS | 完整链路 |
| 10 | TradeIntent Schema 校验 | FAIL | **PASS** | 非法输入 422 |
| 11 | 硬风控 | 部分 | **PASS** | 总仓位/重复/频率已补 |
| 12 | A股模拟成交 | 部分 | **PASS** | 限价/部分成交/撤单/滑点已补 |
| 13 | WebSocket | PASS | PASS | 事件驱动 |
| 14 | 前端状态来自后端 | PASS | PASS | 数据库驱动 |
| 15 | 训练样本持久化 | FAIL | **PASS** | episodes/decisions 落库 |
| 16 | MemoryReview 调用 | FAIL | **PASS** | review 入库 |
| 17 | 候选版本生成 | PASS | PASS | create_candidate |
| 18 | 版本差异 diff | FAIL | **部分** | 回测对比有，结构化 diff 未显式展示 |
| 19 | 验证集比较 | NOT IMPLEMENTED | **PASS** | 真实回测引擎 |
| 20 | 用户批准门 | PASS | PASS | approve 才切换 |
| 21 | 重启恢复 | 部分 | **PASS** | episode/decision/review 持久化 |
| 22 | 真实交易关闭 | PASS | PASS | QMT disabled |
| 23 | 敏感配置隔离 | 部分 | **PASS** | .env.example/.gitignore/git |
| 24 | 迭代有效性证明 | NOT IMPLEMENTED | **BLOCKED** | 机制通，样本量不足 |

## 测试运行结果（修复后）

| 命令 | 结果 |
|---|---|
| `pytest tests/ -q` | **29 passed, 0 failed**（原 6 + 回归 23） |
| `vite build` | 通过 |
| `eslint`（改动文件） | 0 error |
| 端到端（数据/盲测/决策/复盘/回测/批准门） | 全部真实运行通过 |

## 回归测试覆盖（test_regression.py，23 项）

数据隔离、Mock 有界、校验拒污染、Mock 不写正式库、episode/decision/review 持久化、幂等、Schema 校验（缺 reason/缺 rule_ids/仓位超限/负仓位/LIMIT 无价/未知字段）、限价未触价不成交、触价成交、部分成交、撤单、总仓位、重复订单、频率限制、LLM 工厂、真实回测随行情变化、纯文本规则不可执行。
