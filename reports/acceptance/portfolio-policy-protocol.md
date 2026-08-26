# 组合策略协议 (portfolio-policy-protocol.md)

日期：2026-08-27

> 本协议在运行组合验证前写入。所有参数标记 PROVISIONAL_ENGINEERING_DEFAULT。

## 一、组合参数（PROVISIONAL）

| 参数 | 值 |
|---|---|
| 初始资金 | 1,000,000 元 |
| 最大同时持仓 | 6 只 |
| 单笔计划风险 | 账户权益 0.5% |
| 总开放风险 | ≤ 3% |
| 总持仓市值 | ≤ 账户权益 80% |
| 单只股票市值 | ≤ 账户权益 20% |
| 整手 | 100 股 |
| T+1 | 是 |
| 费用/滑点/涨跌停/停牌/部分成交 | 沿用现有规则 |

## 二、同日信号排序（确定性）

1. 合格信号质量分（高→低）
2. 计划盈亏比（高→低）
3. 关键位历史反应次数（高→低）
4. 成交量确认强度（高→低）
5. 股票代码字典序（tie-break）

禁止根据 2024 各 Setup 收益设置排序优先级。

## 三、同日处理顺序（固定）

1. 企业行动处理
2. 昨日订单撮合
3. 止损和退出处理
4. 减仓
5. 新增仓位
6. 加仓
7. 收盘估值
8. 风控快照

## 四、风控拒绝码

PORTFOLIO_MAX_POSITIONS / PORTFOLIO_TOTAL_RISK / PORTFOLIO_GROSS_EXPOSURE / PORTFOLIO_SINGLE_SYMBOL / PORTFOLIO_INSUFFICIENT_CASH / PORTFOLIO_DUPLICATE_ORDER / PORTFOLIO_T1_REJECT / PORTFOLIO_SUSPENDED / PORTFOLIO_LIMIT_BLOCKED

## 五、后验标记

组合政策在查看 2024 信号级结果后配置 → 本次结果标记 `POST_HOC_PORTFOLIO_VALIDATION_2024`，不得升级为全新样本外，不得据以判定 OOS_PASS。
