# 盈利空间与盈亏比 (Profit Space)

> source: BOOK_BASE

## PF01 下一目标关键位
第一盈利空间 = 计划入场价 → 上方最近有效压力区。记录更远压力，不跳过最近压力。

## PF02 风险空间
风险空间 = 计划入场价 → 信号失效位置（Pinbar最低点外、支撑下沿外、假突破低点外、最近有效波段低点外）。

## PF03 盈亏比
`reward = target - entry`，`risk = entry - stop`，`reward_risk_ratio = reward / risk`。
初始最低盈亏比（如1.5）标记 provisional=true。空间不足 → action=WATCH, reason=PF03。

## PF04 大幅跳空
次日开盘高于计划入场太多导致空间收窄/盈亏比失效/距止损过远/接近压力 → 放弃追高。
