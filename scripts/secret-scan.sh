#!/bin/bash
# 提交或推送前的密钥 / 个人信息扫描。有 gitleaks 时同时运行 gitleaks。
# 用法: scripts/secret-scan.sh [目录]   （默认扫描本仓库；在 git 仓库里只扫已跟踪和待提交的文件）
# 发现可疑内容时退出码为 1。
set -uo pipefail
ROOT="$(cd "${1:-$(dirname "${BASH_SOURCE[0]}")/..}" && pwd)"
cd "$ROOT"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
	LIST=$(git -c core.quotePath=false ls-files --cached --others --exclude-standard)
else
	LIST=$(find . -type f -not -path './.git/*' | sed 's|^\./||')
fi
FAIL=0
echo "扫描目录 ${ROOT}（$(printf '%s\n' "$LIST" | grep -c .) 个文件）"

# 1. 不该出现的文件
BAD_NAMES=$(printf '%s\n' "$LIST" | grep -E -i '(^|/)(\.env(\..*)?|.*\.pem|.*\.key|.*\.p12|id_rsa.*|id_ed25519.*|cookies?(\..*)?|credentials?(\..*)?|auth\.json|token(s)?\.json|MEMORY\.md|.*\.sqlite.*|.*\.db)$|(^|/)memory/|(^|/)node_modules/|\.pdf$' |
	grep -v -E '(\.example|\.template)(\.[a-z]+)?$' || true)
if [ -n "$BAD_NAMES" ]; then
	echo "!! 不应提交的文件:"; printf '   %s\n' $BAD_NAMES; FAIL=1
fi

# 2. 内容模式（第三方压缩代码 web/vendor 只查高置信度模式）
STRONG='sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{10,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|Bearer [A-Za-z0-9._~+/=-]{24,}'
GENERIC='(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|ZOTERO_API_KEY|ZOTERO_LIBRARY_ID)["'"'"']?[[:space:]]*[:=][[:space:]]*["'"'"'][^"'"'"'<>[:space:]$]{8,}["'"'"']'
PERSONAL='/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z0-9._%+-]+@(gmail|qq|163|outlook|hotmail|icloud|rice|cityu)\.[A-Za-z.]+'
scan() { # 标签 模式 文件列表
	local label=$1 pattern=$2 hits
	shift 2
	[ $# -gt 0 ] || return 0
	hits=$(grep -n -I -E "$pattern" "$@" 2>/dev/null | cut -c1-200 || true)
	if [ -n "$hits" ]; then
		echo "!! $label:"; printf '%s\n' "$hits" | sed 's/^/   /'; FAIL=1
	fi
}
mapfile_compat() { printf '%s\n' "$LIST" | grep -v -E "$1" | grep . || true; }
ALL_FILES=$(printf '%s\n' "$LIST" | grep . || true)
OWN_FILES=$(mapfile_compat '^paper-reader/web/vendor/|^scripts/secret-scan\.sh$|package-lock\.json$')
IFS=$'\n'
# shellcheck disable=SC2086
scan "疑似密钥（高置信度）" "$STRONG" $(printf '%s\n' "$ALL_FILES" | grep -v '^scripts/secret-scan\.sh$')
# shellcheck disable=SC2086
scan "疑似写死的凭据" "$GENERIC" $OWN_FILES
# shellcheck disable=SC2086
scan "个人路径或邮箱" "$PERSONAL" $OWN_FILES
unset IFS

if command -v gitleaks >/dev/null 2>&1; then
	echo "运行 gitleaks"
	if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
		gitleaks git --no-banner --redact . || FAIL=1
	else
		gitleaks dir --no-banner --redact . || FAIL=1
	fi
else
	echo "（未安装 gitleaks，只做了上面的模式扫描。可选: brew install gitleaks）"
fi
if [ "$FAIL" = 0 ]; then echo "未发现可疑内容。"; fi
exit "$FAIL"
