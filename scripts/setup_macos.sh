#!/usr/bin/env bash
# Mac 本地环境配置（Apple Silicon / Intel）
set -euo pipefail

echo ">>> 检测环境..."
# 检测 Python3
if ! command -v python3 &>/dev/null; then
  echo "错误: 未找到 python3，请先安装 Python 3.11/3.12" >&2
  exit 1
fi
PYVER=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python: $PYVER"

# 检测 Node / npm
if ! command -v node &>/dev/null; then
  echo "错误: 未找到 node，请先安装 Node.js 18+" >&2
  exit 1
fi
echo "Node: $(node --version)"

# 检测 uv（用于 Python 虚拟环境）
if ! command -v uv &>/dev/null; then
  echo "提示: 未找到 uv，尝试用 python3 -m venv"
fi

echo ">>> 创建 Python 虚拟环境..."
cd "$(dirname "$0")/../services/trading-core"
if command -v uv &>/dev/null; then
  uv venv .venv
  uv pip install -e .
else
  python3 -m venv .venv
  .venv/bin/pip install -e .
fi

echo ">>> 安装前端依赖..."
cd "$(dirname "$0")/../apps/web"
npm install

echo ">>> 完成。"
echo "Apple Silicon 提示: 若遇到 numpy/pandas 编译问题，确保 Python 为 3.12+ 的 arm64 版本，或使用 uv 安装预编译 wheel。"
