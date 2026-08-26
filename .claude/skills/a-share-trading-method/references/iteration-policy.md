# 迭代规范 (Iteration Policy)

> source: BOOK_BASE + USER_CONFIRMED

1. 发现问题 → 候选修改 → candidate 版本
2. 训练集回测 → 验证集复测 → 市场阶段拆分 → 新旧对比
3. 用户批准后才 active
4. Agent 不得直接修改 active

## 样本门槛
- 交易样本按多股票、多窗口累计（不要求单股60根K线内30笔）
- 分别统计每种 setup：Pinbar支撑反转/假突破收回/压力突破/突破回踩/震荡支撑反转
- 样本不足 setup 显示 INSUFFICIENT_SAMPLE
- 不为了满足样本数量提高交易频率
