# 裸K价格行为交易系统 V0.1 落地报告

完成时间：2026-08-26

## 一、版本处理

| 版本 | 状态 |
|---|---|
| `PRICE_ACTION_V0_1` | `ACTIVE_FOR_TRAINING` / `NOT_VALIDATED_FOR_LIVE_TRADING`（新 active） |
| `DEMO_BASELINE_STRATEGY` | 降级为 ARCHIVED（仅供系统测试，不再是用户交易系统） |

- PRICE_ACTION_V0_1 可用于历史训练、Mock/真实LLM、walk-forward
- 禁止真实交易、禁止 QMT 自动下单

## 二、修改文件清单

### 后端（价格行为模块，全部新增）

| 文件 | 内容 |
|---|---|
| `ashare_agent/price_action/models.py` | KeyLevel/MarketStructure/PriceActionSignal/PriceActionAnalysis 数据模型 |
| `ashare_agent/price_action/detectors.py` | MarketStructureDetector/KeyLevelDetector/PriceActionSignalDetector/VolumeConfirmationAnalyzer/ProfitSpaceAnalyzer |
| `ashare_agent/price_action/agent.py` | PriceActionAgent（结构→关键位→信号→量→空间→风险→入场） |
| `ashare_agent/strategy/price_action_rules.py` | PRICE_ACTION_V0_1 规则集（来源标记） |
| `scripts/pa_history_validation.py` | 历史验证脚本 |

### 修改

| 文件 | 内容 |
|---|---|
| `strategy/manager.py` | `init_price_action_v0_1()` + validation_status 字段 |
| `api/server.py` | startup 初始化 V0.1、`_price_action_decision` 决策分支、`/api/research/status`、walk-forward 单股票修复 |

### Skill

- `SKILL.md`（精简）
- `references/` 14 个文件（philosophy/market-regime/key-levels/price-action-signals/volume-confirmation/profit-space/entry-rules/exit-rules/position-sizing/pyramiding/risk-rules/prohibited-actions/review-process/iteration-policy）
- `parameters/price-action-v0.1.yaml`
- `examples/` 4 个（human/accepted/rejected/needs-review）

## 三、规则 ID 列表（40+）

- **PA00-PA05** 总原则（价格行为优先/位置比形态重要/关键位是区域/没有空间不交易/风险先于收益/只做可解释）
- **MR01-MR04** 市场结构（上涨/下跌/震荡/不清晰）
- **KL01-KL05** 关键位（支撑/压力/强度/无未来数据/证据）
- **SG01-SG07** 价格行为信号（Pinbar/位置无效Pinbar/假突破/突破/回踩/组合/看跌）
- **VL01-VL04** 成交量（支撑拒绝/突破/回踩/冲突）
- **PF01-PF04** 盈利空间（目标/风险/盈亏比/跳空）
- **EN01-EN06** 入场（日K确认/下一日执行/Pinbar/突破/回踩/T+1）
- **EX01-EX06** 退出（结构止损/跌破支撑/压力拒绝/目标/持仓时间/下一日执行）
- **PS01** 仓位、**PY01-PY04** 金字塔、**NT01-NT12** 禁止条件

## 四、临时参数列表（PROVISIONAL_ENGINEERING_DEFAULT）

以下参数使用工程默认值，**待用户确认**，前端/日志标记 PROVISIONAL：

| 参数 | 默认值 |
|---|---|
| 关键位区域宽度 | 2% |
| 关键位最少反应次数 | 2 |
| Pinbar 影线/实体比例 | 2.0 |
| Pinbar 最大实体幅度 | 3% |
| 突破放量倍数 | 1.5（相对20日中位数） |
| 最低盈亏比 | 1.5 |
| 单笔账户风险 | 1%（待确认） |
| 入场方式 | NEXT_OPEN/SIGNAL_HIGH_BREAK/LIMIT_PULLBACK 三选待确认 |
| 减仓比例 | 待确认 |

## 五、新增测试（12 项，价格行为）

规则来源标记、策略版本隔离、市场结构、关键位无未来泄漏、未确认 pivot 不使用、Pinbar 无关键位不能买、盈亏比不足 WATCH、盈利空间计算、成交量只用过去数据、Agent 引用规则 ID、Agent 不用均线。

**全部测试：64 passed**（原 52 + 价格行为 12）

## 六、历史验证（102 只股票，61711 次决策）

| 维度 | 统计 |
|---|---|
| 覆盖股票 | 102 |
| 总决策次数 | 61711 |
| 信号分布 | NONE 53420 / BULLISH_PINBAR 6581 / FALSE_BREAK 818 / BREAKOUT 471 / RETEST 421 |
| 决策分布 | WATCH 58196（94.3%）/ BUY 3515（5.7%） |
| 市场结构 | RANGE 27648 / DOWNTREND 17223 / UPTREND 14875 / UNCLEAR 1965 |
| 各 setup 触发 | Pinbar 5561 / 假突破 818 / 突破 471 / 回踩 421 |

**结论**：规则能被正确识别和执行——约 5.7% 决策触发 BUY，其余 WATCH 观望，符合「关键位优先、无信号观望」设计。当前目标是验证规则可执行，不是证明赚钱。

## 七、验收标准核对

| 标准 | 结果 |
|---|---|
| PRICE_ACTION_V0_1 成为训练 active | ✅ |
| DEMO_BASELINE 隔离 | ✅ 降级 ARCHIVED |
| Agent 先找关键位再找信号 | ✅ 决策顺序编码实现 |
| 无关键位 Pinbar 不触发买入 | ✅ 测试通过 |
| 成交量作为确认维度 | ✅ |
| 计算到下一压力位盈利空间 | ✅ |
| 计算结构止损和盈亏比 | ✅ |
| 符合 T+1 | ✅（沿用现有风控） |
| 持仓逻辑适配 10~60 日 | ✅ EX05 规则 |
| 不用均线作为核心 | ✅ PA00 + 无均线参数 |
| 关键位无未来泄漏 | ✅ 测试通过 |
| 参数区分用户确认/临时默认 | ✅ source 标记 |
| 前端显示价格行为分析过程 | ⚠️ 部分（事件流显示结构/信号/量能/盈亏比，K线区域绘制未完成） |
| 复盘识别价格行为错误 | ✅ 错误分类模板（review-process.md） |
| 原有测试通过 | ✅ 64 passed |
| 真实交易关闭 | ✅ |
| QMT 未接入 | ✅ |

## 八、仍需用户确认的参数

1. Pinbar 影线与实体比例、理想收盘位置
2. 关键位区域宽度、最少反应次数
3. 突破放量倍数、回踩缩量标准
4. 最低盈亏比、最大允许跳空
5. 单笔账户风险、初始仓位
6. 加仓比例（第一次/第二次）
7. 达到压力区后的减仓比例
8. 是否接受下跌趋势中的支撑反转
9. 偏好的入场方式（三种）
10. 止损是否接受盘中触发
11. 最长持仓处理

## 九、未完成项（诚实说明）

1. **前端 K 线关键位/信号绘制**：关键位数据已通过 `/api/decisions/agent` 的 `price_action_analysis` 返回，但 K 线图上的支撑/压力区域、Pinbar/突破/回踩标记绘制未实现。
2. **回放决策流与价格行为 Agent 的完整 wiring**：`_price_action_decision` 已实现，但需重启后端并端到端验证。

## 十、下一步建议

1. 你确认/修订上述参数 → 更新 yaml 与规则 source 标记
2. 完成前端关键位/信号绘制
3. 配真实 LLM Key → 让真实 LLM 在价格行为框架下输出决策（当前确定性 Agent 已可执行）
4. 用修订后的规则跑 walk-forward 验证各 setup 有效性
