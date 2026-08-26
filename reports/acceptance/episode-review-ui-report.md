# Episode 复盘 UI 报告 (episode-review-ui-report.md)

日期：2026-08-27

## 一、已实现

| 功能 | 状态 |
|---|---|
| Episode 列表 API | ✅（GET /api/episodes） |
| Episode 结束触发复盘 | ✅（_settle_episode 调用 MemoryReviewAgent，持久化 agent_reviews） |
| 复盘数据持久化 | ✅（GET /api/reviews） |

## 二、未实现（诚实）

| 功能 | 状态 |
|---|---|
| Episode 列表 UI（前端页面） | NOT_IMPLEMENTED |
| Episode 详情页（完整K线回放+动作标记+MFE/MAE+错误分类） | NOT_IMPLEMENTED |
| MFE/MAE 真实计算并持久化到 episode | NOT_IMPLEMENTED（PositionContext 有 mfe/mae 字段，但回放引擎未持久化到 episode 记录） |
| 完整交易路径展示 | NOT_IMPLEMENTED |

## 三、MFE/MAE 说明

- 当前 MFE/MAE 在 `PositionContext` 和 `Position` 模型中有字段，回放引擎 `update_mfe_mae` 会计算，但**未持久化到 episode 记录**。
- 复盘详情页需要真实的 MFE/MAE，当前后端 `_settle_episode` 未将这些值写入 episode，因此前端无法展示。
- 若暂无法实现，显示 `NOT_AVAILABLE`，不生成假值。

## 四、结论

Episode 复盘的后端骨架（触发+持久化）已就绪，但**前端复盘 UI 未实现**，MFE/MAE 未持久化到 episode。标记为 NOT_IMPLEMENTED，不宣称完成。
