#!/usr/bin/env bash
# 在 Intel Mac (x86_64) 上一键编译 .app
# 要求：python3 (建议 python.org 官方或 homebrew python-tk)
set -euo pipefail

cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "==> 使用解释器: $($PY -V 2>&1)"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "未找到 python3。请先安装："
  echo "  brew install python-tk@3.11   # 或下载 python.org 官方安装包"
  exit 1
fi

# 安装 PyInstaller
echo "==> 安装 PyInstaller（如果尚未安装）"
$PY -m pip install --user --upgrade pip >/dev/null 2>&1 || true
$PY -m pip install --user pyinstaller || {
  echo "pip 安装失败，尝试 sudo";
  $PY -m pip install pyinstaller
}

echo "==> 清理旧产物"
rm -rf build dist DualAIChat.spec

echo "==> 编译 .app"
$PY -m PyInstaller \
  --windowed \
  --name DualAIChat \
  --osx-bundle-identifier com.MiniMax.dualaichat \
  src/main.py

echo ""
echo "==> 完成：dist/DualAIChat.app"
echo "  双击即可运行；或：open dist/DualAIChat.app"
