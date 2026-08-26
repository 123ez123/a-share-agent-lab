# 安全边界验收报告 (security-report.md)

## 结论摘要

- 真实交易隔离：**PASS**（无 QMT 连接、无真实报单路径）
- 敏感配置隔离：**部分**（无硬编码 Key，但缺少 .env.example 与 .gitignore）

---

## 一、真实交易隔离

| 验证项 | 结果 |
|---|---|
| ENABLE_LIVE_TRADING 默认 false | 是（未定义，等价关闭） |
| 没有 QMT 也能运行 | 是（QmtBrokerAdapter 全部 NotImplementedError） |
| 当前没有真实报单 | 是 |
| AI 没有直接 Broker 对象 | 部分（TraderAgent 只输出 intent，不持 broker；但 server 单例 broker 全局可访问） |
| AI 没有券商密码 | 是 |
| AI 没有交易 Token | 是 |
| QMT 真实下单 | **NOT APPLICABLE**（本阶段不涉及，已正确禁用） |

## 二、前端安全

| 验证项 | 结果 |
|---|---|
| 前端不能绕过 RiskGate | 是（成交只在后端 broker 完成，前端仅发 intent） |
| 修改前端请求不能直接伪造成交 | 是（成交由后端确定性代码执行） |
| API Key 不出现在前端 Bundle | 是（前端无任何 API Key 引用） |
| API Key 不出现在日志 | 是（当前 Mock 无 Key） |

## 三、敏感配置

| 验证项 | 结果 |
|---|---|
| .env.example 存在 | **FAIL**（缺失） |
| .gitignore 存在 | **FAIL**（缺失） |
| 敏感配置提交 Git | N/A（当前非 Git 仓库，但未来接入 Git 后无 .gitignore 会泄露 .env/数据库） |

## 四、风险提示

1. 当前**不是 Git 仓库**，且**缺少 .gitignore**，未来若 `git init` 会误提交 `data/*.db`、`.env`、`node_modules` 等。
2. 缺少 `.env.example` 模板，用户无法得知需要配置哪些环境变量。
3. `QmtBrokerAdapter` 虽正确禁用，但其 `__init__` 的 `enable_live` 参数无显式校验逻辑（仅靠调用方不传）。
