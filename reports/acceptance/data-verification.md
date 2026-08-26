# 数据验证报告 (data-verification.md)

## 结论摘要

- 真实数据下载：**PASS**（Baostock 真实连接成功，返回真实A股数据）
- 真实数据落库：**PASS**（真实价格已写入 SQLite）
- 数据完整性：**FAIL**（数据库被 Mock 数据污染，存在天文数字价格）

---

## 一、真实数据源验证

### 执行命令

```bash
curl -s -X POST http://127.0.0.1:8000/api/data/download \
  -H "Content-Type: application/json" \
  -d '{"symbols":["600519.SH","000001.SZ"],"start_date":"2021-01-01","end_date":"2023-12-31","use_baostock":true}'
```

### 返回结果

```json
{"status":"success","bars_saved":1454}
```

### Baostock 直接连通性验证

```text
login_code: 0  (success)
query sh.600519 2021 日K: rows = 243
样本行: ['2021-01-04', 'sh.600519', '1999.98', '2004.99', '1983.81', '1997.00', '4351400', '8686920261.12', '3', '0.3464', '1', '0']
```

| 验证项 | 结果 |
|---|---|
| 数据提供方 | Baostock（baostock 0.9.3） |
| 下载请求成功 | 是（error_code=0） |
| 股票代码 | 600519.SH, 000001.SZ |
| 起止日期 | 2021-01-01 ~ 2023-12-31 |
| 字段完整（OHLCV + 成交额 + 换手 + ST + 交易状态） | 是 |

## 二、本地数据库验证

### 直接查询 SQLite

```text
数据库: services/trading-core/data/market_data.db
total_bars: 4172
600519.SH: 1043 bars (2020-01-01 ~ 2023-12-29)
000001.SZ: 1043 bars (2020-01-01 ~ 2023-12-29)
```

### 真实价格核对（600519.SH，前复权）

```text
2021-01-04 -> open=1712.52, close=1709.97, volume=4351400, amount=8686920261.12  ← 真实茅台数据 ✓
2021-06-01 -> close=1918.85  ← 真实 ✓
2023-06-01 -> close=1447.43  ← 真实 ✓
000001.SZ 2021-01-04 -> open=15.26, close=14.86  ← 真实平安银行 ✓
```

| 验证项 | 结果 |
|---|---|
| 数据写入本地数据库 | 是 |
| 字段（OHLCV/成交额） | 完整 |
| 停牌/无成交状态字段 | 存在（is_suspended） |
| 重复时间 | 无（GROUP BY symbol,dt 无重复） |
| 倒序时间 | 无（dt 有序） |

## 三、关键问题：数据被 Mock 污染（FAIL）

数据库四个 symbol 中同时混入了 Mock 生成的天文数字价格。实测 `MockDataProvider` 生成的价格随日期指数爆炸：

```text
MockDataProvider('300750.SZ', 2020-01-01 ~ 2023-12-31):
  首3收盘: [20.2, 20.43, 20.69]
  末3收盘: [3.57e+102, 5.47e+102, 8.38e+102]
  最大收盘: 8.38e+102   ← 完全无意义
```

### 数据库污染统计

| symbol | 异常(>1e6) bar 数 | 正常(<1e6) bar 数 |
|---|---|---|
| 600519.SH | 122 | 921 |
| 000001.SZ | 106 | 937 |
| 300750.SZ | 833 | 210 |
| 601318.SH | 833 | 210 |

### 污染机制

1. `server.py` 的 `startup_event` 无条件向 4 个 symbol 写入 Mock 数据（`INSERT OR REPLACE`）。
2. `MockDataProvider` 的价格公式 `cur_price *= (1 + trend + wave)`，其中 `trend` 随 bar 序数线性增长，1043 根后复合爆炸到 1e102。
3. 真实 Baostock 下载用 `INSERT OR REPLACE` 覆盖了 2021-2023 区间，但 2020 年及部分尾部日期仍是 Mock 值。

### 影响

- 回放引擎随机选择时，会抽样到价格为 1e16~1e102 的 Mock bar（实测 seed=99 时 `visible_bars` 收盘价达 1e27~1e102）。
- **训练数据不可信，无法进行有效训练。**

## 四、数据失败与报错

| 验证项 | 结果 |
|---|---|
| 数据下载失败时明确报错 | 部分（Baostock 异常时 `_ensure_login` 静默吞掉异常，无明确报错） |

## 证据文件

- 数据库：`services/trading-core/data/market_data.db`
- 脱敏样本：本报告第三节
