# 验收环境快照

## 验收时间

| 项 | 值 |
|---|---|
| 验收开始时间 | 2026-08-26 21:05:42 (CST) |
| 验收方式 | 独立只读审计 + 运行验证 |

## 运行环境

| 项 | 值 |
|---|---|
| 操作系统 | Windows 10 Pro 10.0.19045 (MINGW64_NT-10.0-19045) |
| Python（系统默认） | 3.14.5 |
| Python（venv，实际运行） | 3.12.13 |
| Node | v24.15.0 |
| pnpm | 11.1.3 |
| uv | 0.11.17 |

## Git 状态

| 项 | 值 |
|---|---|
| 是否为 Git 仓库 | **否**（`git rev-parse` 返回 "not a git repository"） |
| Git 分支 | N/A |
| Git commit | N/A |
| Git status | N/A（无版本控制） |

## 启动命令

| 项 | 命令 |
|---|---|
| 后端启动 | `.venv/Scripts/python.exe -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000` |
| 前端启动 | `npx vite --port 5173 --host 127.0.0.1` |

## 数据库路径

| 项 | 路径 |
|---|---|
| 行情数据库（运行时） | `services/trading-core/data/market_data.db` |
| 策略版本存储 | `services/trading-core/data/strategy_versions.json` |
| 根目录遗留数据 | `data/market_data.db`（548KB，与运行时不同步） |

> 注意：根目录 `data/market_data.db` 与 `services/trading-core/data/market_data.db` 是两个不同文件，后者为实际运行时使用。存在数据目录不一致。

## 环境变量

| 项 | 值 |
|---|---|
| LLM_PROVIDER | 未设置 |
| LLM_BASE_URL | 未设置 |
| LLM_API_KEY | 未设置（脱敏确认：无） |
| LLM_MODEL | 未设置 |
| ENABLE_LIVE_TRADING | 未设置（等价 false） |
| QMT / TUSHARE | 均未设置 |

## 运行模式

| 项 | 值 |
|---|---|
| 当前运行模式 | 历史盲测训练（非实盘） |
| 当前 LLM 模式 | **Mock**（服务端硬编码 `MockLLMProvider()`） |
| ENABLE_LIVE_TRADING | **关闭**（未定义，默认关闭） |
| QMT 真实下单 | 未启用 |
