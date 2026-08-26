# 上游开源项目与许可证记录

本系统复用了以下开源项目，保留其许可证与署名。

## 量化交易底座

| 项目 | 仓库 | Commit Hash | 许可证 | 复用方式 |
|---|---|---|---|---|
| VeighNa (vn.py) | https://github.com/vnpy/vnpy | `fa5206fe63836f3f8cd1ebd7168fbd19a5e2ff09` | MIT | 复用事件驱动/行情/订单/持仓对象设计思想，未直接引用代码 |
| TradingAgents | https://github.com/tauricresearch/tradingagents | `a33fd4c0f134485a43553a2c23a63cb14adbd88f` | MIT | 借鉴多Agent状态流与结构化决策设计 |
| shadcn-admin | https://github.com/satnaing/shadcn-admin | `a6352e7df0de652e4349f6bf53ca246de6ff013f` | MIT | 前端底座模板 |

## 说明

- 上游源码保留在 `upstream/` 目录（仅作参考，未纳入业务代码路径）。
- 本系统通过扩展模块、适配器与独立服务接入上游能力，未直接修改上游代码。
- 完整许可证文本见各上游仓库 `LICENSE` 文件（位于 `upstream/<repo>/LICENSE`）。
