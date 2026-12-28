#!/bin/bash
# 检查 / 安装 Orca 桌面 App，并把 App 自带的 `orca` CLI 链接到 PATH 中。
#
# 用法:
#   scripts/install-orca.sh                 # 只检查：找 Orca.app、链接 CLI、检查前置依赖
#   scripts/install-orca.sh --download      # 没装 Orca 时从 GitHub Releases 下载官方 DMG 并安装
#   scripts/install-orca.sh --check         # 只读检查，不建链接、不下载
# 选项:
#   --app-dir DIR   只在这个目录查找 / 安装 Orca.app（默认 /Applications，其次 ~/Applications）
#   --bin-dir DIR   放 `orca` 链接的目录（默认 ~/.local/bin）
#   --no-link       不创建 CLI 链接
# 环境变量:
#   ORCA_DMG_URL    覆盖下载地址（默认按 CPU 架构选 orca-macos-arm64.dmg / orca-macos-x64.dmg）
#   ORCA_TEAM_ID    期望的开发者 Team ID（默认 6CX3WHS9HZ，即本机已装 Orca 的签名者）
set -euo pipefail

APP_DIR=/Applications
APP_DIR_SET=0
BIN_DIR="$HOME/.local/bin"
DOWNLOAD=0
CHECK=0
LINK=1
while [ $# -gt 0 ]; do
	case "$1" in
	--download) DOWNLOAD=1 ;;
	--check) CHECK=1; LINK=0 ;;
	--no-link) LINK=0 ;;
	--app-dir) APP_DIR="${2:?--app-dir 需要目录}"; APP_DIR_SET=1; shift ;;
	--bin-dir) BIN_DIR="${2:?--bin-dir 需要目录}"; shift ;;
	-h|--help) sed -n '2,16p' "$0"; exit 0 ;;
	*) echo "未知参数: $1" >&2; exit 2 ;;
	esac
	shift
done
TEAM_ID="${ORCA_TEAM_ID:-6CX3WHS9HZ}"
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
bad() { printf '  \033[31m✗\033[0m %s\n' "$*"; }

[ "$(uname -s)" = Darwin ] || { echo "本脚本只支持 macOS。" >&2; exit 1; }
case "$(uname -m)" in
arm64) ASSET=orca-macos-arm64.dmg ;;
x86_64) ASSET=orca-macos-x64.dmg ;;
*) echo "未知 CPU 架构 $(uname -m)" >&2; exit 1 ;;
esac
DMG_URL="${ORCA_DMG_URL:-https://github.com/stablyai/orca/releases/latest/download/$ASSET}"

verify_app() { # 校验签名、公证和开发者 Team ID
	local app=$1 team
	codesign --verify --deep --strict "$app" 2>/dev/null || { bad "代码签名校验失败: $app"; return 1; }
	team=$(codesign -dv "$app" 2>&1 | sed -n 's/^TeamIdentifier=//p')
	[ "$team" = "$TEAM_ID" ] || { bad "签名 Team ID 为 '${team:-无}'，期望 $TEAM_ID"; return 1; }
	spctl -a -t exec "$app" 2>/dev/null || { bad "Gatekeeper 未放行（未公证？）: $app"; return 1; }
}

find_app() { # 给了 --app-dir 时只看那个目录
	local dirs=("$APP_DIR")
	[ "$APP_DIR_SET" = 1 ] || dirs+=("$HOME/Applications")
	for dir in "${dirs[@]}"; do
		if [ -d "$dir/Orca.app" ]; then
			echo "$dir/Orca.app"
			return 0
		fi
	done
	return 1
}

download_app() ( # 在子 shell 里运行，退出时一定卸载 DMG 并删除临时文件
	set -euo pipefail
	[ -e "$APP_DIR/Orca.app" ] && { bad "$APP_DIR/Orca.app 已存在，不覆盖。"; exit 1; }
	mkdir -p "$APP_DIR"
	tmp=$(mktemp -d)
	mnt="$tmp/mnt"
	trap 'hdiutil detach -quiet "$mnt" 2>/dev/null || true; rm -rf "$tmp"' EXIT
	echo "下载 $DMG_URL"
	curl -fL --retry 3 --progress-bar -o "$tmp/orca.dmg" "$DMG_URL"
	mkdir "$mnt"
	hdiutil attach -quiet -nobrowse -readonly -mountpoint "$mnt" "$tmp/orca.dmg"
	src=$(find "$mnt" -maxdepth 1 -name 'Orca.app' -type d | head -1)
	[ -n "$src" ] || { bad "DMG 中没有 Orca.app"; exit 1; }
	verify_app "$src"
	ditto "$src" "$APP_DIR/Orca.app"
	ok "已安装到 $APP_DIR/Orca.app"
)

echo "== Orca 桌面 App"
if APP=$(find_app); then
	ok "找到 $APP"
elif [ "$DOWNLOAD" = 1 ] && [ "$CHECK" = 0 ]; then
	download_app
	APP="$APP_DIR/Orca.app"
else
	bad "没有找到 Orca.app。"
	cat <<EOF
    手动安装（推荐）:
      1. 打开 https://github.com/stablyai/orca/releases/latest
      2. 下载 ${ASSET}（Apple 芯片选 arm64，Intel 选 x64）
      3. 双击 DMG，把 Orca 拖进“应用程序”文件夹
      4. 第一次从“应用程序”里打开 Orca，按提示完成首次设置
    或者让本脚本自动下载安装: scripts/install-orca.sh --download
EOF
	exit 1
fi
VERSION=$(defaults read "$APP/Contents/Info.plist" CFBundleShortVersionString 2>/dev/null || echo 未知)
ok "版本 ${VERSION}（$(defaults read "$APP/Contents/Info.plist" CFBundleIdentifier 2>/dev/null)）"
if verify_app "$APP"; then ok "签名与公证校验通过（Team ID ${TEAM_ID}）"; fi

echo "== orca CLI"
CLI="$APP/Contents/Resources/bin/orca"
[ -x "$CLI" ] || { bad "App 内没有 CLI: $CLI"; exit 1; }
ok "App 自带 CLI: $CLI"
if [ "$LINK" = 1 ]; then
	mkdir -p "$BIN_DIR"
	if [ -L "$BIN_DIR/orca" ] && [ "$(readlink "$BIN_DIR/orca")" = "$CLI" ]; then
		ok "已链接 $BIN_DIR/orca"
	elif [ -e "$BIN_DIR/orca" ] || [ -L "$BIN_DIR/orca" ]; then
		warn "$BIN_DIR/orca 已存在且不是指向本 App 的链接，未覆盖。"
	else
		ln -s "$CLI" "$BIN_DIR/orca"
		ok "已创建链接 $BIN_DIR/orca -> $CLI"
	fi
	case ":$PATH:" in
	*":$BIN_DIR:"*) ok "$BIN_DIR 已在 PATH 中" ;;
	*) warn "$BIN_DIR 不在 PATH 中。请在 ~/.zshrc 末尾加一行后重开终端: export PATH=\"$BIN_DIR:\$PATH\"" ;;
	esac
	if [ -x "$BIN_DIR/orca" ]; then
		ok "orca --version: $(ORCA_CLI_COMMAND= "$BIN_DIR/orca" --version 2>&1 | head -1)"
	fi
else
	ok "orca --version: $(ORCA_CLI_COMMAND= "$CLI" --version 2>&1 | head -1)"
fi
warn "在 Orca 自己打开的终端里，orca 已自动在 PATH 中；上面的链接只为普通终端准备。"

echo "== 前置依赖（只检查，不自动安装）"
need() { # 名称 命令 用途 安装提示
	if command -v "$2" >/dev/null 2>&1; then ok "$1: $(command -v "$2")  — $3"; else bad "$1 未安装 — $3。安装: $4"; fi
}
optional() { # 同上；缺失时只提示，不算问题
	if command -v "$2" >/dev/null 2>&1; then ok "$1: $(command -v "$2")  — $3"; else warn "$1 未安装（可选）— $3。需要时安装: $4"; fi
}
if command -v python3 >/dev/null && python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
	ok "Python $(python3 -c 'import platform; print(platform.python_version())') — 阅读器、skills 脚本"
else
	bad "需要 Python 3.9+ — 阅读器、skills 脚本。安装: xcode-select --install 或 brew install python"
fi
need git git "克隆本仓库" "xcode-select --install"
need "Codex CLI" codex "Orca 代理、学术专家机器人、阅读器问答" "npm install -g @openai/codex，然后运行 codex login"
need "Claude Code" claude "Orca 代理、阅读器问答（可选）" "curl -fsSL https://claude.ai/install.sh | bash，然后运行 claude auth login"
optional Node.js node "网页检索 MCP（可选：Obsidian MCP）；代理自带联网搜索时可不装" "brew install node"
optional uv uv "只给可选的 Zotero MCP 用" "brew install uv"
need pdftotext pdftotext "阅读器问答检索相关页（可选）、精读取文" "brew install poppler"
need pdfinfo pdfinfo "research-wiki 入库时核对页数（可选）" "brew install poppler"
need pandoc pandoc "精读报告 Markdown 转 PDF" "brew install pandoc"
need xelatex xelatex "精读报告中文 PDF 排版" "brew install --cask mactex-no-gui"
echo "完成。（✗ 表示缺少会影响对应功能的工具，! 表示可选项；检查本身不会因缺少依赖而失败）"
