# Mac 兼容报告 (macos-compatibility-report.md)

状态：**MAC_CODE_COMPATIBLE / MAC_HARDWARE_NOT_VERIFIED**

## 一、结论

业务代码使用相对路径（`data/market.db` 等），无 Windows 硬编码路径，代码级跨平台兼容。但未在 Mac 实机验证，故标记 `MAC_HARDWARE_NOT_VERIFIED`。

## 二、新增脚本

| 脚本 | 用途 |
|---|---|
| [setup_macos.sh](scripts/setup_macos.sh) | 检测 Python/Node，创建 venv，安装依赖 |
| [run_backend_macos.sh](scripts/run_backend_macos.sh) | 启动后端 |
| [run_frontend_macos.sh](scripts/run_frontend_macos.sh) | 启动前端 |
| [run_all_macos.sh](scripts/run_all_macos.sh) | 同时启动前后端 |
| [test_macos.sh](scripts/test_macos.sh) | 运行测试 |

## 三、跨平台处理

- Python 路径：脚本内用 `.venv/bin/python`（Mac/Linux）vs `.venv/Scripts/python.exe`（Windows），通过脚本隔离
- 业务代码：全部相对路径，无 `C:\` 硬编码
- 依赖检测：脚本检测 python3/node/uv，缺失时给出明确提示

## 四、Apple Silicon 提示

脚本已内置提示：若 numpy/pandas 编译问题，需 Python 3.12+ arm64 版本，或用 uv 安装预编译 wheel。

## 五、QMT 边界

- QMT/MiniQMT 不作为 Mac 本地功能实现（QMT 仅 Windows）
- 预留未来「Mac 训练端连接 Windows 下单网关」的接口边界（QmtBrokerAdapter 已禁用）
- 当前仍禁止真实报单

## 六、未验证项

- Mac 实机运行（无 Mac 环境，未验证）
- 前端在 Mac 浏览器实机渲染
