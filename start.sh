#!/bin/bash
cd "$(dirname "$0")"
echo "=============================="
echo "  AI 模拟交易系统启动中..."
echo "=============================="

if [ ! -d "venv" ]; then
    echo "[1/3] 创建虚拟环境..."
    python3 -m venv venv
fi

echo "[2/3] 安装依赖..."
source venv/bin/activate
pip install -q -r requirements.txt

echo "[3/3] 启动服务器..."
echo ""
echo "  访问地址: http://localhost:8000"
echo "  按 Ctrl+C 停止"
echo ""
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
