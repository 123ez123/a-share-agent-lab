# 前端交互审计报告 (frontend-interaction-report.md)

审计日期：2026-08-26

## 一、按钮审计表

当前前端入口为 [ConsolePage.tsx](apps/web/src/components/ConsolePage.tsx)（直接挂载，模板页面已不渲染）。

| # | 控件名称 | 所在区域 | 预期行为 | 后端 API | 成功反馈 | 失败反馈 | 实现状态 | 验证方式 |
|---|---|---|---|---|---|---|---|---|
| 1 | 随机新局 | 控制条 | 创建并持久化 Episode | POST /api/replay/start | K线加载 | 409 显示 ERROR 状态 | ✅ 已实现 | 代码+实测 |
| 2 | 前进1根 | 控制条 | 前进一根K线 | POST /api/replay/step?steps=1 | K线更新 | 无 episode 时禁用 | ✅ 已实现 | 代码 |
| 3 | 前进5根 | 控制条 | 前进五根K线 | POST /api/replay/step?steps=5 | K线更新 | 同上 | ✅ 已实现 | 代码 |
| 4 | 自动播放/暂停 | 控制条 | 定时前进 | 前端 interval 调 step | 持续更新 | 无 episode 禁用 | ✅ 已实现 | 代码 |
| 5 | 买入30% | 控制条 | 用户 BUY 决策 | POST /api/decisions/human | 订单/持仓更新 | 风控拒绝提示 | ✅ 已实现 | 代码+实测 |
| 6 | 卖出全部 | 控制条 | 用户 SELL 决策 | POST /api/decisions/human | 同上 | T+1 拒绝提示 | ✅ 已实现 | 代码 |
| 7 | 让 AI 分析 | 控制条 | Agent 价格行为决策 | POST /api/decisions/agent | 事件流+关键位 | 无 episode 禁用 | ✅ 已实现 | 代码+实测 |
| 8 | 紧急熔断 | 状态栏 | 触发/解除硬风控熔断 | POST /api/system/emergency-stop | 状态切换 | 无 | ✅ 已实现 | 代码+实测 |
| 9 | 日志筛选 | 事件流 | 按 Agent 筛选 | 前端过滤 | 过滤生效 | 无 | ✅ 已实现 | 代码 |

## 二、硬性规则核对

1. ✅ 无「点击无反应」按钮（所有可见按钮均调用真实业务逻辑）
2. ✅ 已实现按钮调用后端 API，非纯动画
3. ⚠️ 暂未实现功能（ADD/REDUCE/CANCEL/WATCH/HOLD 用户动作）当前未暴露为按钮，需在训练台补全
4. ✅ 网络错误：handleStart 409 显示 ERROR 状态
5. ⚠️ loading 与防重复：isStarting/isAgentBusy 已实现，但其它按钮缺少 loading
6. ✅ 成功后刷新真实状态（fetchAccount）
7. ⚠️ 危险操作（卖出全部）无二次确认
8. ✅ 按钮有可访问名称与禁用状态

## 三、已知缺口（本轮补全中）

- 完整动作按钮（WATCH/HOLD/ADD/REDUCE/CANCEL）尚未暴露
- 用户决策表单（Setup/支撑/压力/失效/信心）尚未接入前端
- 用户 vs Agent 对比展示未接入
- 危险操作二次确认未实现

这些属于 P1-P3 前端训练台范畴，后端 API 已就绪，前端待接线。

## 四、浏览器验证

- 后端已重启加载 PRICE_ACTION_V0_2 + 用户决策扩展 API
- 实测：随机新局 → 前进 → AI 分析 → 价格行为决策（结构/关键位/信号）返回真实数据
- 前端 build 通过，eslint 通过
