# LLM 验证报告 (llm-verification.md)

## 结论摘要

- 当前 LLM 模式：**Mock**（确定性规则系统，非真实大模型）
- 真实模型：**BLOCKED**（无 API Key，且服务端未按环境变量选择 Provider）
- Mock 明确性：**PASS**（页面标注 Mock，输出确定性）

---

## 一、实际代码与配置检查

| 检查项 | 结果 | 证据 |
|---|---|---|
| 当前 LLMProvider | `MockLLMProvider` | [server.py:47](services/trading-core/ashare_agent/api/server.py#L47) 硬编码 `llm_provider: LLMProvider = MockLLMProvider()` |
| 当前模型名称 | mock-engine-v1 / mock-tech-v1 | [llm.py](services/trading-core/ashare_agent/agents/llm.py) |
| 是否 Mock 模式 | 是 | 见上 |
| 是否存在真实 HTTP 请求 | 否（当前运行） | Mock 无网络请求 |
| 是否记录模型/Token/耗时 | 部分 | LLMResponse 含 token_count/duration_ms/model_name/cost_estimate |
| 是否设置超时/重试 | 超时有（30s），重试无 | OpenAICompatibleProvider.timeout |
| API Key 是否只从环境变量读取 | 是（仅 OpenAICompatibleProvider 读取 os.getenv） | [llm.py:106-108](services/trading-core/ashare_agent/agents/llm.py#L106) |
| 是否存在固定文本决策 | 是（Mock 为固定规则） | Mock 返回固定 JSON |
| 是否存在定时生成的假 Agent 日志 | 否 | 未发现定时器伪造日志 |

### 关键缺口（FAIL）

服务端启动时**硬编码**了 `MockLLMProvider()`，**没有**读取 `LLM_PROVIDER` 环境变量来选择 `OpenAICompatibleProvider`。即使用户在 `.env` 配置了真实 API Key，`server.py` 也不会切换到真实模型。

`OpenAICompatibleProvider` 类存在且实现正确（读环境变量、httpx 请求、JSON 解析），但它从未被 `server.py` 使用。

---

## 二、Mock 模式验证（PASS）

| 验证项 | 结果 |
|---|---|
| 无 API Key 也能运行 | 是 |
| 输出确定可复现 | 是（固定规则，无随机） |
| 页面明确标注 Mock | 是（顶部状态栏 "LLM · Mock 模式"） |
| Mock 结果伪装成真实 AI | 否（明确标注） |

Mock 决策逻辑：根据 `system_prompt` 是否含"技术分析"分派 tech 响应；否则根据 `consecutive_up`/`consecutive_down` 返回 HOLD/BUY/SELL。属于**固定规则系统**，非真实 LLM。

## 三、真实模型模式（BLOCKED）

- 未配置 API Key，无法执行真实请求。
- 无测试 nonce 记录（因 BLOCKED）。
- 明确说明：当前 Agent 实际是 **Mock 规则系统**，不是真实大模型。

## 四、结论

当前系统**没有接入真实大模型**，且服务端未实现按环境变量切换真实模型的能力（虽有 Provider 类但未接线）。这属于实现缺口，而非环境阻塞。
