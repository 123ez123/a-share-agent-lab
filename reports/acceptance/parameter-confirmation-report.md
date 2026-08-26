# 参数确认页报告 (parameter-confirmation-report.md)

日期：2026-08-27

## 一、已实现（后端）

| 功能 | 状态 |
|---|---|
| 参数元数据 API | ✅（GET /api/parameters：参数名/中文解释/合理范围/来源/影响） |
| 参数修改生成候选版本 | ✅（POST /api/parameters/candidate：新候选+old/new diff+PENDING_USER_APPROVAL） |
| 不覆盖 active | ✅（create_candidate 不激活） |
| 批准/拒绝 | ✅（POST /api/strategies/{id}/approve|reject） |

## 二、来源标签

严格区分：`BOOK_BASE` / `USER_CONFIRMED` / `PROVISIONAL_ENGINEERING_DEFAULT` / `LLM_PROPOSED`

当前参数元数据中，所有数值参数标记 `PROVISIONAL_ENGINEERING_DEFAULT`。

## 三、保留为 provisional（本轮不调整）

- `stop_buffer_pct=0.5%`
- `account_risk_per_trade=0.5%`

## 四、未实现（诚实）

| 功能 | 状态 |
|---|---|
| 参数确认页前端 UI | NOT_IMPLEMENTED（后端 API 已就绪，前端页面未做） |
| 参数 diff 可视化 | NOT_IMPLEMENTED（后端返回 old/new，前端未展示） |
| 审计日志 | 部分（版本记录保存，但无独立审计日志表） |

## 五、结论

参数确认的后端 API 已就绪，但前端页面未实现。批准只能进入"待验证"状态（当前 approve 直接切 active，需后续改为 PENDING_VALIDATION 状态）。
