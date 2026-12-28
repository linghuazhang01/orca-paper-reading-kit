#!/bin/bash
# 启动本地论文阅读器（只监听 127.0.0.1）。示例:
#   scripts/start-reader.sh                # 默认端口 18764；被别的程序占用时自动换临时端口
#   scripts/start-reader.sh --open         # 启动并在浏览器打开
#   scripts/start-reader.sh --port 18780   # 指定端口（被占用且不是阅读器时报错）
# 可选配置: 把 config/kit.env.example 复制为 config/kit.env 后修改。
set -euo pipefail
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$KIT/config/kit.env" ]; then
	set -a
	# shellcheck disable=SC1091
	. "$KIT/config/kit.env"
	set +a
fi
# 从 Finder 双击启动时 PATH 很短；问答需要找到 codex / claude CLI，pdftotext 可选。
export PATH="$HOME/.local/bin:$HOME/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
	echo "需要 Python 3.9 或更高版本（当前: $("$PY" --version 2>&1 || echo 未找到)）" >&2
	exit 1
fi
cd "$KIT/paper-reader"
exec "$PY" -B server.py "$@"
