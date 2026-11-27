#!/bin/sh
# credcheck 一键安装 / 更新。
#
#   curl -LsSf https://raw.githubusercontent.com/Ls-WanMeng/CredCheck/main/install.sh | sh
#   sh install.sh                     # 已经 clone 到本地也行
#   sh install.sh <wheel 路径或网址>   # 指定包，跳过查 Release（离线/本地验证用）
#
# 装法按顺序挑：uv tool > pipx > pip（--user，不用 sudo）。
# 配置写在包目录里，所以要装进自己能写的环境，别用系统全局 pip。
# 解释器推荐 3.13 及以上，实测 3.12 跑得动；版本不匹配时问一句要不要继续。
# 装完直接启动 credcheck；被 `credcheck update` 调用时（CREDCHECK_UPDATE=1）不提问也不启动。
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

# 2. 解释器版本：推荐 ≥3.13；3.12 实测可用；再低就强装（忽略 requires-python）
force=""
py=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        py=$candidate
        break
    fi
done
if [ -n "$py" ]; then
    ver=$("$py" -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])' 2>/dev/null || echo 0)
    if [ "$ver" -lt 313 ]; then
        say "注意：$("$py" -V 2>&1) 低于推荐的 Python 3.13（实测 3.12 能正常用）。"
        if [ "$ver" -lt 312 ]; then
            force=--ignore-requires-python
            say "也低于最低支持的 3.12，装的时候会跳过版本限制，能不能跑起来自己看着办。"
        fi
        if [ -n "${CREDCHECK_UPDATE:-}" ]; then
            :   # credcheck update 自己调过来的，不再打扰
        elif [ -t 0 ]; then
            printf '版本不匹配，继续安装？[y/N] ' >&2
            ans=n
            read -r ans || true
            case $ans in
                [yY] | [yY][eE][sS]) ;;
                *) die "已中止：装个 Python 3.13 再跑。" ;;
            esac
        else
            say "非交互执行（管子里没有键盘），默认继续。"
        fi
    fi
fi

# 3. 装：uv tool > pipx > pip
if command -v uv >/dev/null 2>&1; then
    say "用 uv tool 安装…"
    uv tool install --force "$target"
elif command -v pipx >/dev/null 2>&1; then
    say "用 pipx 安装…"
    pipx install --force "$target"
else
    [ -n "$py" ] || die "没找到 python，先装 Python 3.13 及以上。"
    say "用 ${py} -m pip 安装…"
    if [ -n "${VIRTUAL_ENV:-}" ]; then
        "$py" -m pip install --upgrade --force-reinstall --no-deps $force "$target"
    else
        "$py" -m pip install --user --upgrade --force-reinstall --no-deps $force "$target"
    fi
fi

# 4. 装完直接跑一次
if [ -n "${CREDCHECK_UPDATE:-}" ]; then
    say ""
    say "更新完成。"
elif command -v credcheck >/dev/null 2>&1; then
    say ""
    say "装好了，直接启动 credcheck。"
    exec credcheck
else
    say ""
    say "装好了，但当前 shell 的 PATH 里还没有 credcheck；新开一个终端再跑 credcheck。"
fi
