#!/bin/bash
# Job Search Agent - Mac 一键启动脚本
# 使用方法: 双击运行或在终端执行 ./start.sh

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "🚀 启动 Job Search Agent..."
echo ""

# 检查 UV 是否安装
if ! command -v uv &> /dev/null; then
    echo "❌ 未检测到 UV 包管理器"
    echo "   请先安装: curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo ""
    read -p "按回车键退出..."
    exit 1
fi

# 检查虚拟环境
if [ ! -d ".venv" ]; then
    echo "📦 首次运行，正在安装依赖..."
    uv sync
    
    echo "🌐 安装 Playwright 浏览器..."
    uv run playwright install chromium
    echo ""
fi

# 检查 .env 文件
if [ ! -f ".env" ]; then
    echo "⚠️  未找到 .env 配置文件"
    echo "   正在从模板创建..."
    cp .env.example .env
    echo "   请编辑 .env 文件配置 LLM API 密钥"
    echo ""
fi

# 启动服务
echo "✅ 环境检查完成"
echo "🌐 启动 Web 服务..."
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  访问地址: http://localhost:8000"
echo "  默认账号: admin / admin123"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "按 Ctrl+C 停止服务"
echo ""

# 启动服务并自动打开浏览器
uv run python main.py server
