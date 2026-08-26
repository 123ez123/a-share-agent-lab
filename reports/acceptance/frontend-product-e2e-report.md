# 前端产品端到端验收报告 (frontend-product-e2e-report.md)

日期：2026-08-27

## 一、Playwright 验收结果（真实浏览器，非 build/eslint）

### 训练闭环（e2e.mjs）
| 项 | 结果 |
|---|---|
| 页面加载连接后端 | ✅ |
| 创建盲测 Episode | ✅ |
| 下一根K线前进 | ✅ |
| 支撑区画线保存 | ✅ |
| 用户提交前无 Agent 判断 | ✅ |
| 用户提交后显示 Agent 判断 | ✅ |
| 刷新恢复 | ✅ |
| 控制台错误 | 0 |

### 面板导航（e2e2.mjs）
| 项 | 结果 |
|---|---|
| Episode 历史页 | ✅ |
| 对比统计页 | ✅ |
| 参数页 + 来源标签 | ✅ |
| 返回训练台 | ✅ |
| 控制台错误 | 0 |

### 候选安全门（API 验证）
| 项 | 结果 |
|---|---|
| 首次批准不切 active | ✅ |
| 未验证激活 409 | ✅ |
| 验证后激活 | ✅ |

## 二、测试

- 后端 99 项测试通过
- 前端 build 通过

## 三、未完成（诚实）

| 项 | 状态 |
|---|---|
| SVG 拖动调整/点击创建画线 | NOT_IMPLEMENTED（仅工具栏输入创建+删除） |
| 对比统计按股票/时间/Setup 筛选 + 展开原始样本 | NOT_IMPLEMENTED（基础统计展示已做） |
| 参数 diff 可视化 | NOT_IMPLEMENTED（后端返回 diff，前端未展示） |
| 混淆矩阵单元格点击展开 | NOT_IMPLEMENTED |
| MFE/MAE 前端图表展示 | NOT_IMPLEMENTED（后端已计算，前端复盘详情未画浮动盈亏路径图） |
| 2024-2025 真样本外数据 | BLOCKED |

## 四、截图

- apps/web/screenshots/e2e-training.png
- apps/web/screenshots/e2e2-panels.png

## 五、Git commit

- P0 状态机：`fix: enforce candidate validation and activation gate`
- P1 MFE/MAE：`feat: add episode review and excursion metrics`
- P1-P3 前端：`feat: add parameter and comparison dashboards + episode review UI`
