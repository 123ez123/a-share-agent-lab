---
name: a-share-trading-method
description: A-Share personal trading methodology skill and rule base for AI Agent training
---

# A股个人交易方法体系 (A-Share Trading Method Skill)

本 Skill 定义了受训 Agent 在 A 股历史行情与模拟实盘中必须遵守的决策准则与风控红线。

## 规则架构

- `MR` (Market Regime): 市场大势与板块环境
- `EN` (Entry Rules): 入场与开仓信号
- `EX` (Exit Rules): 止盈与止损离场
- `PS` (Position Sizing): 仓位与资金管理
- `RK` (Risk Rules): 风控与流动性红线
- `PA` (Prohibited Actions): 绝对禁止行为

## 核心准则速查

1. **[MR01] 顺势交易**：只在上升趋势或右侧突破确认后建仓。
2. **[EN01] 均线多头共振**：MA5 > MA10 > MA20 时优先寻找分时低吸或突破点。
3. **[EN03] 放量突破**：突破近期震荡高点必须伴随成交量大于 5 日均量 1.3 倍。
4. **[EX01] 止损铁律**：单笔亏损达到买入均价 -7% 或跌破关键支撑位必须全额止损。
5. **[EX02] 移动止盈**：浮盈超过 10% 后，以最高点回撤 4% 作为移动止盈线。
6. **[PS01] 单票上限**：单只标的开仓金额不得超过总资产 30%。
7. **[RK01] T+1 与流动性约束**：严禁在涨停板追买、跌停板割肉（遵循流动性撮合无法成交机制）。
8. **[PA01] 严禁左侧猜底**：禁止在连续大跌或均线空头排列时无量盲目抄底。

## 参考细则文档

- 市场环境: [market-regime.md](references/market-regime.md)
- 入场规则: [entry-rules.md](references/entry-rules.md)
- 离场规则: [exit-rules.md](references/exit-rules.md)
- 仓位管理: [position-sizing.md](references/position-sizing.md)
- 风控红线: [risk-rules.md](references/risk-rules.md)
- 禁止行为: [prohibited-actions.md](references/prohibited-actions.md)
- 迭代规范: [iteration-policy.md](references/iteration-policy.md)
