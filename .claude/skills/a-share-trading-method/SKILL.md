---
name: a-share-trading-method
description: A股裸K价格行为交易系统 V0.1（Price Action）——关键位优先的只做多日K波段交易方法
---

# A股裸K价格行为交易系统 V0.1

A-Share Price Action System V0.1

基于许佳聪《裸K线交易法：价格行为全面详解》公开核心框架，结合用户明确交易习惯。

**状态**：`ACTIVE_FOR_TRAINING` / `NOT_VALIDATED_FOR_LIVE_TRADING`
（可用于历史训练、Mock/真实LLM、walk-forward；禁止真实交易与QMT自动下单）

## 核心约定（USER_CONFIRMED）

- 市场：A股 | 方向：只做多 | 制度：T+1
- 主周期：日K | 通常持仓：10~60 个交易日
- 主要观察：裸K、成交量、支撑位、压力位
- 核心原则：关键位优先，K线信号必须发生在有意义的关键位附近
- 均线不作为核心交易依据

## 规则 ID 前缀

- `PA` 总原则 | `MR` 市场结构 | `KL` 关键位 | `SG` 价格行为信号
- `VL` 成交量 | `PF` 盈利空间 | `EN` 入场 | `EX` 退出
- `PS`/`PY` 仓位/金字塔 | `NT` 禁止条件

## 来源标记

- `BOOK_BASE` = 书本公开框架
- `USER_CONFIRMED` = 用户明确确认
- `PROVISIONAL_ENGINEERING_DEFAULT` = 工程临时默认（待用户确认）

## 详细文档

- [交易哲学](references/philosophy.md)
- [市场结构](references/market-regime.md)
- [关键位](references/key-levels.md)
- [价格行为信号](references/price-action-signals.md)
- [成交量确认](references/volume-confirmation.md)
- [盈利空间](references/profit-space.md)
- [入场规则](references/entry-rules.md)
- [退出规则](references/exit-rules.md)
- [仓位管理](references/position-sizing.md)
- [金字塔加仓](references/pyramiding.md)
- [风控规则](references/risk-rules.md)
- [禁止行为](references/prohibited-actions.md)
- [复盘流程](references/review-process.md)
- [迭代规范](references/iteration-policy.md)

## 参数

- [price-action-v0.1.yaml](parameters/price-action-v0.1.yaml)
