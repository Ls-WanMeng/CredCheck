#!/usr/bin/env python3
"""自更新：查 GitHub 最新 Release，和本地版本比一比，旧就重装。

安装走仓库根目录的 install.sh（优先 wheel，没有就退回 .tar.gz）；拿不到脚本或本机
没有 sh 时，退回自己拼 pip / uv 命令直接装。仓库地址只认下面 REPO 这一行。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from importlib import metadata

from .messages import get as t

PACKAGE = "credcheck"
REPO = "Ls-WanMeng/CredCheck"
API = "https://api.github.com/repos/%s/releases/latest"
RAW = "https://raw.githubusercontent.com/%s/main/install.sh"
TIMEOUT = 15


class UpdateError(Exception):
    """网络、解析、仓库里没东西，都归到这里，run_update 统一打一行提示。"""


def repo_slug():
    """把 REPO 归一成 owner/repo：顺手认 https / git@ 链接和结尾的 .git。"""
    slug = REPO.strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/",
                   "git@github.com:", "github.com/"):
        if slug.startswith(prefix):
            slug = slug[len(prefix):]
            break
    if slug.endswith(".git"):
        slug = slug[:-4]
    return slug.strip("/")


def installed_version():
    """装着的版本；从源码里跑（没装过）就返回空串，当旧版处理。"""
    try:
        return metadata.version(PACKAGE)
    except Exception:
        return ""


def version_key(text):
    """把 v0.1.0 这类标签拆成 (0,1,0)，逐段比大小；没有数字就算最小。"""
    return tuple(int(n) for n in re.findall(r"\d+", str(text)))


def _headers(accept):
    return {
        "User-Agent": "%s/%s" % (PACKAGE, installed_version() or "dev"),
        "Accept": accept,
    }


def _get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers=_headers(accept))
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(t("update.no_release", repo=repo_slug())) from None
        raise UpdateError(t("update.net_fail", error="HTTP %s" % e.code)) from None
    except urllib.error.URLError as e:
        raise UpdateError(t("update.net_fail", error=e.reason)) from None
    except ValueError:
        raise UpdateError(t("update.net_fail", error="返回的不是 JSON")) from None


def _fetch_text(url):
    """取一段纯文本（install.sh）。失败抛异常，由调用方决定要不要退回。"""
    req = urllib.request.Request(url, headers=_headers("text/plain"))
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


def latest_release():
    """查最新 Release，返回 (标签, 安装包地址)。

    优先纯 Python wheel，其次任意 wheel，都没有才退回 .tar.gz。
    """
    data = _get(API % repo_slug())
    if not isinstance(data, dict):
        raise UpdateError(t("update.net_fail", error="返回格式不对"))

    tag = str(data.get("tag_name") or "")

    def by_ext(ext):
        return [a for a in (data.get("assets") or [])
                if str(a.get("name") or "").endswith(ext)]

    wheels = by_ext(".whl")
    pure = [a for a in wheels if "-py3-none-any.whl" in str(a.get("name"))]
    picked = pure or wheels or by_ext(".tar.gz")
    if not picked:
        raise UpdateError(t("update.no_wheel", tag=tag or "-", repo=repo_slug()))
    return tag, str(picked[0].get("browser_download_url") or "")


def _sh():
    for name in ("sh", "bash"):
        found = shutil.which(name)
        if found:
            return found
    return None


def install_with_script(target):
    """下载仓库根目录的 install.sh 并执行，把 target 交给它装。

    返回它的退出码；拿不到脚本或本机没有 sh 时返回 None，让上层退回直接装。
    """
    sh = _sh()
    if sh is None:
        return None
    try:
        text = _fetch_text(RAW % repo_slug())
    except Exception:
        return None
    try:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False,
                                          encoding="utf-8", newline="\n")
    except OSError:
        return None
    try:
        with tmp:
            tmp.write(text)
        print(t("update.script", target=target))
        # 告诉脚本这是更新流程：别问版本、别装完再弹一次界面
        env = dict(os.environ, CREDCHECK_UPDATE="1")
        return subprocess.run([sh, tmp.name, target], check=False, env=env).returncode
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def _has_pip():
    try:
        return subprocess.run([sys.executable, "-m", "pip", "--version"],
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False).returncode == 0
    except OSError:
        return False


def install_cmd(url):
    """选一条能装进当前解释器的命令：pip 优先，没有 pip 就用 uv（uv tool 装的就没 pip）。"""
    if _has_pip():
        return [sys.executable, "-m", "pip", "install",
                "--upgrade", "--force-reinstall", "--no-deps", url]
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--python", sys.executable,
                "--reinstall", "--no-deps", url]
    return None


def run_update(argv=None):
    if "USER" in repo_slug() or not repo_slug():
        print(t("update.unconfigured"))
        return 2
    print(t("update.checking", repo=repo_slug()))
    try:
        tag, url = latest_release()
    except UpdateError as e:
        print(str(e))
        return 1

    current = installed_version()
    print(t("update.current", current=current or "-", latest=tag or "-"))
    if current and version_key(tag) <= version_key(current):
        print(t("update.latest", version=current))
        return 0

    print(t("update.need", latest=tag or "-"))
    code = install_with_script(url)
    if code is None:
        print(t("update.script_fallback"))
        cmd = install_cmd(url)
        if cmd is None:
            print(t("update.no_installer", cmd="pip install --upgrade --force-reinstall " + url))
            return 1
        try:
            code = subprocess.run(cmd, check=False).returncode
        except OSError as e:
            print(t("update.fail", code=0, error=e))
            return 1
    if code:
        print(t("update.fail", code=code, error=""))
        return 1
    print(t("update.done", version=tag.lstrip("vV")))
    return 0
