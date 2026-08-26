# Playwright 端到端验收报告 (playwright-e2e-report.md)

日期：2026-08-27

## 一、执行方式

使用 Playwright + Edge 内核真实启动前后端后执行（非 build/eslint）。

```bash
node e2e.mjs  # 启动浏览器 → 访问 http://127.0.0.1:5173 → 逐项交互断言
```

## 二、验收结果

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 页面加载并连接后端 | ✅ |
| 2 | 创建盲测 Episode 并加载 K 线 | ✅ |
| 3 | 下一根 K 线按钮前进 | ✅ |
| 4 | 支撑区画线保存 | ✅ |
| 5 | 用户提交前无 Agent 判断 | ✅ |
| 6 | 用户提交后显示 Agent 同时点判断 | ✅ |
| 7 | 刷新后页面恢复 | ✅ |
| 8 | 页面按钮数量（21 个） | ✅ |
| 9 | 浏览器控制台错误 | ✅ 0 错误 |

## 三、截图

- `apps/web/screenshots/e2e-training.png`

## 四、修复记录

- WATCH 动作映射 WAIT（价格行为动作 vs TradeIntent 动作）
- ADD→BUY、REDUCE→SELL 映射
- Agent 判断触发条件从硬编码 V0_2 改为 `name.startswith("PRICE_ACTION")`

## 五、未覆盖（诚实）

以下项本轮未在 Playwright 中逐一验证，需下一轮补充：
- 拖动（仅实现创建/删除，未实现 SVG 拖动）
- 自动播放/暂停/继续
- 压力区/入场/止损/目标线（仅测支撑区）
- 后端断开/WebSocket 断开提示
- 非法动作按钮禁用状态逐项
- 复盘详情页
- 参数确认页
- 对比统计页
