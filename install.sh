#!/bin/sh
# credcheck 一键安装 / 更新。
#
#   curl -LsSf https://raw.githubusercontent.com/Ls-WanMeng/CredCheck/main/install.sh | sh
#   sh install.sh                     # 已经 clone 到本地也行
#   sh install.sh <wheel 路径或网址>   # 指定包，跳过查 Release（离线/本地验证用）
#
# 装法按顺序挑：uv tool > pipx > pip（--user，不用 sudo）。
# 配置写在包目录里，所以要装进自己能写的环境，别用系统全局 pip。
set -eu

REPO="Ls-WanMeng/CredCheck"
API="https://api.github.com/repos/${REPO}/releases/latest"

say() { printf '%s\n' "$*"; }
die() { printf '%s\n' "$*" >&2; exit 1; }

target=${1:-}

# 1. 没给参数就去 GitHub 找最新 Release 里的 wheel
if [ -z "$target" ]; then
    command -v curl >/dev/null 2>&1 || die "需要 curl，先装一个再跑。"
    say "正在查 ${REPO} 的最新 Release…"
    json=$(curl -fsSL "$API" 2>/dev/null) || die "查不到 Release 信息：网络不通，或仓库还没发 Release。"
    target=$(printf '%s\n' "$json" \
        | grep -o '"browser_download_url":[[:space:]]*"[^"]*\.whl"' \
        | sed -e 's/.*"\(https[^"]*\)"/\1/' \
        | head -n 1) || true
    if [ -n "$target" ]; then
        say "找到 wheel：$target"
    else
        # 没有 wheel 才退回源码包，这条路要现场构建
        target=$(printf '%s\n' "$json" \
            | grep -o '"browser_download_url":[[:space:]]*"[^"]*\.tar\.gz"' \
            | sed -e 's/.*"\(https[^"]*\)"/\1/' \
            | head -n 1) || true
        [ -n "$target" ] || die "最新 Release 里既没有 .whl 也没有 .tar.gz。"
        say "没有 wheel，退回源码包：$target"
    fi
fi

# 2. 装：uv tool > pipx > pip
if command -v uv >/dev/null 2>&1; then
    say "用 uv tool 安装…"
    uv tool install --force "$target"
elif command -v pipx >/dev/null 2>&1; then
    say "用 pipx 安装…"
    pipx install --force "$target"
else
    py=""
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            py=$candidate
            break
        fi
    done
    [ -n "$py" ] || die "没找到 python，先装 Python 3.13 及以上。"
    say "用 ${py} -m pip 安装…"
    if [ -n "${VIRTUAL_ENV:-}" ]; then
        "$py" -m pip install --upgrade --force-reinstall --no-deps "$target"
    else
        "$py" -m pip install --user --upgrade --force-reinstall --no-deps "$target"
    fi
fi

say ""
say "装好了。跑 credcheck --help 看看；第一次查某个平台会问你凭据。"
