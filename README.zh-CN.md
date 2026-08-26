# A-Share Agent Lab (A股历史训练与AI交易Agent系统)

基于成熟量化交易框架（VeighNa）与多Agent协作结构（TradingAgents）改造的A股历史盲测训练与自我迭代系统。

## 核心能力

1. **历史盲测回放**：随机抽取A股历史行情，严格隐藏标的名称、代码、真实日期，并保证无未来数据泄漏。
2. **确定性指标计算**：本地严谨计算 MA5、MA10、MA20、MA60、成交量均线、振幅与阶段高低点。
3. **A股模拟券商**：严格执行 T+1、100股整手、印花税、过户费、佣金及涨跌停流动性撮合限制（次日开盘价撮合）。
4. **硬风控网关**：代码级硬风控拥有最终否决权，支持最大单票仓位、组合回撤限制与一键紧急熔断。
5. **动态3D神经网络机器人**：基于 React Three Fiber 构建具有持续呼吸与多状态反应的AI核心，由真实后端事件驱动。
6. **策略安全迭代**：通过 Claude Code Skill 规范规则体系，Agent 复盘生成的候选版本必须经样本外验证与用户手动批准方可生效。

## 快速启动 (Windows PowerShell)

### 1. 初始化环境与安装依赖
```powershell
.\scripts\setup.ps1
```

### 2. 启动后端 API 服务 (端口 8000)
```powershell
.\scripts\run_backend.ps1
```

### 3. 启动动态前端控制台 (端口 5173)
```powershell
.\scripts\run_frontend.ps1
```

### 4. 运行全套自动化测试
```powershell
.\scripts\test.ps1
```

## 环境变量配置 (可选)

在 `services/trading-core` 下配置 `.env`：
```text
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=deepseek-chat
```
*如未配置 API Key，系统默认无缝启用内置高保真 `MockLLMProvider`，保证零成本本地全功能运行。*
