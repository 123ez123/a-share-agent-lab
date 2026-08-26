# 研究数据可信性修复报告（复权 + 指标 + 样本量 + 样本外验证）

完成时间：2026-08-26

## 一、复权实现公式

### 数据层分离

Baostock 下载不复权（adjustflag=3）与后复权（adjustflag=1）两份数据：

```text
raw_price(t)     = 不复权价格（open/high/low/close）
hfq_price(t)     = 后复权价格
adj_factor(t)    = hfq_close(t) / raw_close(t)
```

数据库按此存储：`raw_open/raw_high/raw_low/raw_close` + `adj_factor`，不保存「以今天为锚点的前复权价」。

### 点时间动态复权

对每个历史训练 episode，假设截止时间为 T，只能使用 `trade_date <= T` 的价格与复权因子：

```text
adjusted_price(t, T) = raw_price(t) × adj_factor(t) ÷ adj_factor(T)，其中 t <= T
```

- **撮合/涨跌停/订单成交**：使用原始价格（raw）
- **技术指标（MA 等）**：使用截止 T 动态计算的复权价格
- **复权锚点**：每个 episode 保存 `anchor_dt`（= T）与 `anchor_factor`（= adj_factor(T)）
- 不同截止时间得到不同的复权序列
- 禁止全局提前计算一份「今天视角」的 qfq 数据供所有历史回放使用

## 二、未来泄漏测试证据（7 项专项测试，全部通过）

| 测试 | 结果 |
|---|---|
| T 之后发生分红送转，T 时点观察不变 | PASS |
| 修改未来 adj_factor，当前技术指标不变 | PASS |
| 同一股票不同截止日期用不同锚点 | PASS（t1 在 T=t2 锚点下 50，T=t3 锚点下 25） |
| 撮合价格等于原始价格 | PASS |
| MA 指标用动态复权序列 | PASS |
| 涨跌停用原始价格 | PASS |
| 复权因子缺失标记 CORPORATE_ACTION_UNSUPPORTED | PASS |

测试文件：[test_adjustment.py](services/trading-core/tests/test_adjustment.py)

## 三、指标计算公式与审计

### Sharpe / Sortino

```text
Sharpe = mean(daily_returns) / std(daily_returns) × sqrt(252)
Sortino = mean(daily_returns) / downside_std × sqrt(252)
```

基于**连续的日净值收益序列**（含空仓日），而非交易级收益。日收益 = (equity_t - equity_{t-1}) / equity_{t-1}，equity 每日计入未实现盈亏。

### 指标确定性测试（11 项，全部通过）

恒定正/负收益、零波动、样本不足、equity curve 连续日净值、已知回撤、NaN/Infinity 防护等。测试文件：[test_metrics.py](services/trading-core/tests/test_metrics.py)

## 四、V1.2 原指标异常（Sharpe=-0.95 / excess=40.13%）解释

原 V1.2 结果来自**单一股票、单一 2021-2023 时段、仅 6 笔交易**：

- `total_return_pct = -6.81%`（策略绝对亏损）
- `benchmark_return_pct = -46.94%`（该股票同期大跌，买入持有）
- `excess_return_pct = -6.81 - (-46.94) = 40.13%`（策略相对跑赢 40 个百分点，但绝对亏损）
- `sharpe = -0.95`（策略自身日收益序列均值为负）

**三者方向不一致的原因**：超额收益是「相对收益」（策略相对 benchmark 的差值），Sharpe 是「绝对风险调整收益」（策略自身收益序列）。该股票大跌时，策略少亏即可产生正超额收益，但自身收益仍为负。

**结论**：40.13% 超额收益不能证明 V1.2 更优——绝对亏损、6 笔交易样本不足、单一股票。

## 五、股票池构成（102 只）

| 板块 | 数量 |
|---|---|
| 主板 | 62 |
| 创业板 | 25 |
| 科创板 | 15 |
| **合计** | **102** |

- 数据日期范围：2021-01-01 ~ 2023-12-31（部分股票 2019-2023）
- 总 bar 数：87211
- 污染行数：0
- 数据源：BAOSTOCK（唯一）
- 覆盖不同行业、大盘/中盘/小盘
- 下载报告：`data/pool_download_report.json`（目标 100，成功 72 新 + 28 已存在，失败 0）

## 六、walk-forward 验证结果

配置：train_len=300 bar，val_len=60 bar，step_len=60 bar，102 只股票独立滚动。

| 指标 | 值 |
|---|---|
| 覆盖股票数 | 102 |
| 总窗口数 | 928 |
| 候选（V1.1）优于 active | 398 |
| 候选劣于 active | 390 |
| 平手 | 140 |

**结论**：候选与 active 在 928 个窗口中几乎打平（398 vs 390），**候选无显著优势**。

## 七、V1.0 与 V1.2 真实对比（同条件）

| 维度 | V1.0（active） | 候选（V1.1，原 V1.2 规则） |
|---|---|---|
| 仓位上限 | 0.30 | 0.25 |
| 止损 | 0.07 | 0.05 |
| 止盈 | 0.15 | 0.12 |
| 均线周期 | 5/10 | 5/15 |
| 放量倍数 | 1.0 | 1.5 |
| walk-forward 优于对方窗口数 | 390 | 398 |

**结论**：候选规则（更高放量确认 + 更紧止损）未带来跨窗口的稳定优势，几乎打平。

## 八、是否达到晋级门槛

**未达到。** 晋级门槛评估结果：`INSUFFICIENT_SAMPLE`

- 最后窗口完整交易数 0 < 30（门槛）
- 候选未在多数窗口显著优于 active（398/928 = 42.9% < 50%）

系统正确返回「样本不足，不显示建议升级」，未因单一时段的正超额收益而误判。

## 九、仍然存在的限制

1. **样本不足**：单只股票在 60 bar 验证窗口内常无完整交易（30 笔门槛未达）。
2. **无真实 LLM**：Mock 模式，真实模型未接入（本轮不要求）。
3. **真实用户交易方法未填写**：仍为 DEMO_BASELINE，规则 UNCONFIGURED。
4. **复权因子精度**：adj_factor 由 hfq/raw 推导，含四舍五入误差（round 10 位）。
5. **公司行为处理**：无法精确处理的公司行为标记为 CORPORATE_ACTION_UNSUPPORTED（数据缺失时）。

## 十、验收标准核对

| 标准 | 结果 |
|---|---|
| 未来复权因子不影响当前观察 | ✅ 专项测试通过 |
| 指标与撮合使用不同但一致价格体系 | ✅ 原始价撮合/复权价指标 |
| Sharpe 确定性测试通过 | ✅ 11 项 |
| 解释 V1.2 原指标异常 | ✅ 见第四节 |
| ≥100 只股票下载 | ✅ 102 只 |
| 正式库污染行 0 | ✅ |
| walk-forward ≥3 窗口 | ✅ 928 窗口 |
| V1.0/V1.2 同条件重新验证 | ✅ 398 vs 390 |
| 样本不足不晋级 | ✅ INSUFFICIENT_SAMPLE |
| 前端真实指标 | ✅ 数据库驱动，无结果显示 -- |
| 新增测试通过 | ✅ 52 项（原 29 + 复权 7 + 指标 11 + walk-forward 5） |
| 真实交易关闭 | ✅ |
| QMT 未接入 | ✅ |
| 不破坏现有功能 | ✅ 回放/持久化/风控/机器人均正常 |
