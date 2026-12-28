#!/bin/bash
# 在 Finder 里双击即可启动阅读器并打开浏览器。保留弹出的终端窗口，按 Ctrl+C 停止。
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/start-reader.sh" --open "$@"
