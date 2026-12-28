#!/bin/bash
# 安装三项论文 skills。示例:
#   scripts/install-skills.sh                      # 装到 Codex（~/.codex/skills）
#   scripts/install-skills.sh --target all         # Codex + Claude Code
#   scripts/install-skills.sh --target orca-bot --bot-dir ~/.orca/bots/bot
#   scripts/install-skills.sh --check --target all # 只检查，不写文件
set -euo pipefail
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
exec "$PY" -B "$KIT/scripts/install_skills.py" "$@"
