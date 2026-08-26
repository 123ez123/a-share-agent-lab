# 自我迭代机制验收报告 (iteration-report.md)

## 结论摘要

- 层次 A（机制存在）：**部分**（版本管理骨架存在，但验证是硬编码假数据）
- 层次 B（行为真改变）：**部分**（diff 未实现，规则变更后 Agent 读取新规则可行）
- 层次 C（迭代有效性）：**NOT IMPLEMENTED**（无真实样本外回测，无法证明有效性）

---

## 一、层次 A：机制是否存在

| 步骤 | 是否实现 | 证据 |
|---|---|---|
| 发现失败案例 | 否（MemoryReviewAgent 从未被调用） | server.py 无调用点 |
| 生成候选修改 | 部分（`create_candidate` 需手动提供 rules） | manager.py |
| 创建 candidate 版本 | 是 | manager.py `create_candidate` |
| 保存版本差异（diff） | **否**（无 diff 计算） | manager.py |
| 运行训练集 | **否**（validate_candidate 返回硬编码值） | manager.py |
| 运行验证集 | **否** | 同上 |
| 输出对比 | 否（无 comparison 接口） | — |
| 等待用户批准 | 是 | approve/reject 端点 |

### 关键问题：验证指标是硬编码假数据

`strategy/manager.py` 的 `validate_candidate` 返回的是写死的常量：

```python
# Simulate rigorous out-of-sample validation metrics
train_return_pct=28.6, val_return_pct=19.4, test_return_pct=16.8,
max_drawdown_pct=9.8, sharpe_ratio=1.78, ...
```

**这不是真实回测结果**，是硬编码占位。违反了"不得使用假收益证明真实功能"。

## 二、层次 B：行为是否真的改变

| 验证项 | 结果 |
|---|---|
| active 版本保持不变（未批准） | 是（approve 才切换 is_active） |
| candidate 有明确 diff | **否**（无 diff） |
| 相同输入新旧版本输出不同 | 未验证（无真实规则差异案例） |
| 候选引用新增规则 ID | 未验证 |
| 未批准前正式 Agent 用旧版本 | 是（get_active_strategy） |
| 重启后 active 不变 | 是（JSON 持久化） |

## 三、层次 C：迭代是否有效

**NOT IMPLEMENTED**：不存在真实样本外回测引擎，无法计算总收益/超额收益/最大回撤/Sharpe/Sortino/胜率/盈亏比/Profit Factor/换手率/费用/规则违反次数/分市场阶段表现。

因此无法回答"是否只靠提高仓位增加收益""是否过拟合"等有效性判断。

**结论**：迭代机制仅打通了"版本管理 + 批准门"骨架，验证与有效性层面完全未实现。

## 四、用户批准门

| 方向 | 结果 |
|---|---|
| 未批准 → active 不变 | 是 |
| 批准 → candidate 变 active | 是（approve 端点） |
| 拒绝 → 保存原因 + active 不变 | 是（reject 端点，原因追加到 description） |
| 审计记录 | 部分（策略文件记录状态，无完整审计日志） |
