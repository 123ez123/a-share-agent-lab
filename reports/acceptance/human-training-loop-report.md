# 用户盲测训练闭环报告 (human-training-loop-report.md)

完成日期：2026-08-26

## 一、用户训练闭环

### 已实现

1. **Episode 生命周期**：创建（`POST /api/replay/start`，持久化到 episodes 表）→ 前进/暂停/继续（`/api/replay/step`）→ 结束（`/api/replay/end`，触发 MemoryReviewAgent 复盘）
2. **用户决策持久化**：`POST /api/decisions/human` 保存 action + 价格行为详情（setup/支撑/压力/失效/入场/止损/目标/信心/画线/可见最后一根K线）到 decisions 表 details 字段
3. **Agent 同时点判断**：用户提交后返回 Agent 判断（不提前显示，避免影响首次判断）
4. **决策时点未来隔离**：记录 `visible_last_bar`，画线/决策绑定用户实际可见的最后一根K线

### 前端

- 完整动作按钮：WATCH/BUY/HOLD/ADD/REDUCE/SELL
- 决策表单：主 Setup 选择、判断理由、结构失效价、信心等级
- Agent 同时点判断展示（用户提交后）
- 风控拒绝/成功反馈

## 二、数据库新增

- `decisions.details` 列（TEXT，JSON）：用户价格行为决策详情（含画线）

## 三、学习闭环（未完成部分）

- MemoryReviewAgent 复盘已接线（`_settle_episode`），但「汇总用户偏好 → 生成候选规则建议 → 记录来源/原因/影响范围 → 批准门」的完整链条尚未实现。
- 候选版本审批：已实现 approve/reject 端点 + 不自动激活，但前端审批 UI 未接线。

## 四、诚实说明

- **不是模型微调**：回放轮数不等于「神经网络训练轮数」，前端应诚实展示「已完成回放轮次」，不虚假显示训练轮数。
- **一致率不是准确率**：用户判断是训练标签，不代表天然正确。
- LLM 为 Mock 时明确显示 `MOCK / 未调用真实模型`。

## 五、未完成 / BLOCKED

| 项 | 状态 |
|---|---|
| 画线交互（K线图上拖动标记支撑/压力/入场/止损/目标） | NOT_IMPLEMENTED（数据持久化已就绪，前端画线交互未实现） |
| 用户 vs Agent 对比统计（混淆矩阵/一致率） | NOT_IMPLEMENTED（原始决策已持久化，统计聚合未实现） |
| Episode 复盘 UI（完整交易路径/MFE/MAE/错误分类） | NOT_IMPLEMENTED（后端 review 已持久化，前端展示未实现） |
| 参数确认页（读取 YAML，确认/修改参数生成候选） | NOT_IMPLEMENTED |
| 2024-2025 样本外数据下载 | BLOCKED（未执行下载） |
| Mac 实机验证 | MAC_HARDWARE_NOT_VERIFIED |
