# 用户 vs Agent 对比报告 (user-agent-comparison-report.md)

日期：2026-08-27

## 一、已实现

| 功能 | 状态 |
|---|---|
| 用户提交后才返回 Agent 判断 | ✅（后端 submit_human_decision 用户决策持久化后生成 agent_judgment） |
| 用户提交前不返回 Agent 判断 | ✅（Playwright 验证：提交前无 Agent 判断卡片） |
| 对比卡片展示（动作/Setup/支撑/压力/止损/盈亏比/规则ID/理由） | ✅（前端 agentJudgment 展示） |
| 对比统计聚合 API | ✅（/api/comparison/stats：动作一致率/Setup一致率/混淆矩阵） |

## 二、对比统计接口

`GET /api/comparison/stats` 返回：
- human_sample_count / agent_sample_count
- compared_count / uncomparable_count
- action_agreement_rate（动作一致率，非准确率）
- setup_agreement_rate
- confusion_matrix（动作混淆矩阵）
- setup_agreement（按 Setup 分类一致率）

## 三、未实现（诚实）

| 功能 | 状态 |
|---|---|
| 支撑区重叠率 / 压力区重叠率 | NOT_IMPLEMENTED |
| 止损位置平均偏差 | NOT_IMPLEMENTED |
| 用户覆盖 Agent 次数 / Agent 被纠正次数 | NOT_IMPLEMENTED |
| 对比统计前端页面（可展开原始决策/按股票时间Setup筛选） | NOT_IMPLEMENTED（后端 API 已就绪，前端页面未做） |

## 四、语义说明

- 一致率 ≠ 准确率。用户判断是训练标签，不代表天然正确。
- 无样本时返回 `null`（前端显示 `--`），不显示 0%。
