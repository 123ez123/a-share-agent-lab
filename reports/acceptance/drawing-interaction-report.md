# 画线交互报告 (drawing-interaction-report.md)

日期：2026-08-27

## 一、已实现

| 功能 | 状态 | 说明 |
|---|---|---|
| 支撑区创建 | ✅ | 画线工具栏选择类型+输入价格，POST /api/drawings |
| 压力区创建 | ✅ | 同上（类型 RESISTANCE） |
| 入场/止损/目标线创建 | ✅ | 类型 ENTRY/STOP/TARGET |
| 删除画线 | ✅ | DELETE /api/drawings/{id} |
| 清空画线 | ✅ | POST /api/drawings/clear |
| 刷新恢复 | ✅ | GET /api/drawings，Playwright 验证 |
| 区域显示（SVG 覆盖层） | ✅ | DrawingOverlay 组件绘制半透明区域 |
| Agent 关键位区分 | ✅ | 不同颜色（用户 vs Agent） |
| 可见时间校验 | ✅ | 后端校验 visible_step <= cursor，禁止未来 |

## 二、未实现（诚实）

| 功能 | 状态 | 原因 |
|---|---|---|
| SVG 拖动调整画线 | NOT_IMPLEMENTED | 本轮实现创建/删除，拖动需坐标同步回调，未完成 |
| 点击图表直接画线 | NOT_IMPLEMENTED | 当前用工具栏输入价格，非图表点击 |
| 缩放/滚动后覆盖层精确对齐 | 部分 | DrawingOverlay 监听 resize + visible range，但未做完整验证 |

## 三、数据结构

- 表：`drawings`（drawing_id/episode_id/symbol/visible_bar_time/drawing_type/price_lower/price_upper/created_at）
- 后端校验：visible_bar_time（step_index）不能超过当前 cursor
