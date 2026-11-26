#!/usr/bin/env python3
"""自更新：查 GitHub 最新 Release 里的 wheel，和本地版本比一比，旧就地重装。

仓库地址就下面 REPO 这一行，填 owner/repo，也可以直接粘 https://github.com/... 的链接，
拼 API 和下载地址时会自己剥掉前缀。没填就没法更新，其它功能不受影响。
"""
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from importlib import metadata

from .messages import get as t

PACKAGE = "credcheck"
REPO = "Ls-WanMeng/CredCheck"
API = "https://api.github.com/repos/%s/releases/latest"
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


def _get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "%s/%s" % (PACKAGE, installed_version() or "dev"),
        "Accept": "application/vnd.github+json",
    })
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


def latest_release():
    """查最新 Release，返回 (标签, wheel 下载地址)。挑纯 Python 包优先。"""
    data = _get(API % repo_slug())
    if not isinstance(data, dict):
        raise UpdateError(t("update.net_fail", error="返回格式不对"))

    tag = str(data.get("tag_name") or "")
    wheels = [a for a in (data.get("assets") or [])
              if str(a.get("name") or "").endswith(".whl")]
    pure = [a for a in wheels if "-py3-none-any.whl" in str(a.get("name"))]
    picked = pure or wheels
    if not picked:
        raise UpdateError(t("update.no_wheel", tag=tag or "-", repo=repo_slug()))
    return tag, str(picked[0].get("browser_download_url") or "")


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
