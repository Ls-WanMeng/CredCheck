#!/usr/bin/env python3
"""credcheck 主程序：命令行入口、凭据存取、终端渲染框架。

平台模块（qwen.py / deepseek.py 等）只负责自己的接口，向这里暴露约定好的几个名字：

    SLUG         平台短名，同时是 accounts.yaml / messages.yaml 里的配置节点名
    FIELDS       凭据字段清单，元素形如
                 {"key": "ak", "label_key": "qwen.field.ak", "secret": True, "optional": False}
                 secret 表示输入时不回显，optional 表示缺了也能用，
                 ask 配合 optional 用：可选但仍要在向导里问一句（回车跳过）
    fetch(vals)  取数，返回报告 dict；关键项失败要抛 ApiError
    summary(rep) 一句话结论，向导验证通过时打印
    render(rep)  把报告转成终端文本行（标题行和分隔线由本模块加）

配置只有 yaml，都在 CredCheck-config/ 下：
    accounts.yaml  各平台凭据（600，git 里忽略）
    messages.yaml  全部界面文案
    state.yaml     上次查了哪些平台（不带参数时就按它来，-a 才查全部）
配置只认 yaml，不靠环境变量；只有 --edit 会看 VISUAL/EDITOR 挑编辑器。
参数解析、向导、脱敏、格式化都在本模块。
"""
import argparse
import getpass
import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import yamlconf
from .messages import CONFIG_DIR, block, get as t

ACCOUNTS_FILE = os.path.join(CONFIG_DIR, "accounts.yaml")
ACCOUNTS_HEADER = """# credcheck 凭据｜权限 600，别提交，别发给别人
# 每个平台一个节点，字段名和代码里 FIELDS 的 key 对应

"""
STATE_FILE = os.path.join(CONFIG_DIR, "state.yaml")
STATE_HEADER = """# credcheck 运行状态｜记着上次查了哪些平台，删掉就重新学
# last: 逗号分隔的平台短名

"""
RULE = "  " + "─" * 36
ATTEMPTS = 3


class ApiError(Exception):
    """平台返回的错误。code/message 统一解析，平台专属提示走 hint()。"""

    def __init__(self, raw, status=0):
        self.status = status
        self.raw = raw
        try:
            d = json.loads(raw)
        except (TypeError, ValueError):
            d = {}
        err = d.get("error") if isinstance(d.get("error"), dict) else {}
        self.code = str(d.get("Code") or d.get("code") or err.get("code")
                         or ("HTTP%s" % status if status else "Unparseable"))
        # DeepSeek 把可读分类放在 error.type 里（authentication_error 等），一起拿来匹配提示
        self.type = str(err.get("type") or "")
        self.message = str(d.get("Message") or d.get("message") or err.get("message")
                           or str(raw)[:200])
        self.request_id = str(d.get("RequestId") or d.get("requestId")
                              or err.get("request_id") or "")
        super().__init__("%s: %s" % (self.code, self.message))

    def hint(self, table=None):
        for key, text in (table or {}).items():
            if self.code.startswith(key) or (self.type and self.type.startswith(key)):
                return text
        return ""


# ---------- 平台 ----------

def get_json(url, api_key, params=None, timeout=20):
    """带 Bearer 的 GET，返回解析后的 JSON；任何失败都转成 ApiError，别打断别的平台。"""
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + api_key,
        "Accept": "application/json",
    }, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl.create_default_context()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise ApiError(e.read().decode("utf-8", "replace"), e.code) from None
    except urllib.error.URLError as e:
        raise ApiError(json.dumps({"Code": "NetworkError",
                                   "Message": "连不上 %s：%s" % (url, e.reason)},
                                  ensure_ascii=False), 0) from None
    try:
        return json.loads(raw)
    except ValueError:
        raise ApiError(json.dumps({"Code": "Unparseable",
                                   "Message": str(raw)[:200]},
                                  ensure_ascii=False), 0) from None


def providers():
    """延迟导入：平台模块反过来 from .main import，这时本模块已经装配好了。"""
    from . import (deepseek, kimi, minimax, novita, openrouter, qwen,
                   siliconflow, stepfun, teleai)
    return {
        "qwen": qwen,
        "deepseek": deepseek,
        "kimi": kimi,
        "siliconflow": siliconflow,
        "stepfun": stepfun,
        "minimax": minimax,
        "openrouter": openrouter,
        "novita": novita,
        "teleai": teleai,
    }


def title_of(provider):
    return t(provider.SLUG + ".title")


def hints_of(provider):
    return block(provider.SLUG + ".hints")


# ---------- 凭据 ----------

def required_keys(provider):
    return [f["key"] for f in provider.FIELDS if not f.get("optional")]


def load_credentials(provider):
    """从 accounts.yaml 取该平台的凭据；凑不齐必填项就返回 None。"""
    section = yamlconf.read(ACCOUNTS_FILE).get(provider.SLUG)
    if not isinstance(section, dict):
        return None
    vals = {}
    for f in provider.FIELDS:
        value = section.get(f["key"])
        if value is not None and str(value).strip():
            vals[f["key"]] = str(value).strip()
    if not all(vals.get(k) for k in required_keys(provider)):
        return None

    vals["note"] = str(section.get("note") or "")
    # 老凭据没备注字段：这次问一句补上
    vals["missing_note"] = "note" not in section
    return vals


def save_credentials(provider, vals, note=None):
    """写回 accounts.yaml：只动自己这个节点，别的平台和备注保持原样。"""
    data = yamlconf.read(ACCOUNTS_FILE)
    section = data.get(provider.SLUG)
    if not isinstance(section, dict):
        section = {}
    for f in provider.FIELDS:
        if vals.get(f["key"]):
            section[f["key"]] = vals[f["key"]]
    if note is not None:
        section["note"] = note
    data[provider.SLUG] = section
    yamlconf.write(ACCOUNTS_FILE, data, mode=0o600, header=ACCOUNTS_HEADER)
    print(t("common.saved", path=ACCOUNTS_FILE))


def drop_credentials(provider):
    """--reset：把这个平台的节点删掉，其它平台和文案都不碰。"""
    data = yamlconf.read(ACCOUNTS_FILE)
    if provider.SLUG not in data:
        return False
    data.pop(provider.SLUG)
    yamlconf.write(ACCOUNTS_FILE, data, mode=0o600, header=ACCOUNTS_HEADER)
    return True


def mask(token):
    token = str(token or "")
    return "****" if len(token) < 9 else "%s****%s" % (token[:4], token[-4:])


# ---------- 上次查过的平台 ----------

def load_last():
    """读 state.yaml 里的 last，返回平台短名列表；读不出就当没记录。"""
    value = yamlconf.read(STATE_FILE).get("last")
    if not isinstance(value, str):
        return []
    return [n.strip() for n in value.split(",") if n.strip()]


def save_last(targets):
    """记下这次查了哪些平台，下次不带参数就按这个来；写不进去不影响查询。"""
    try:
        yamlconf.write(STATE_FILE, {"last": ",".join(targets)}, header=STATE_HEADER)
    except OSError:
        pass


def import_accounts(path):
    """--import：读一个 yaml，逐平台校验后合并进 accounts.yaml（别的平台保持原样）。"""
    plats = providers()
    if not os.path.exists(path):
        print(t("account_io.import_missing", path=path))
        return 1
    incoming = yamlconf.read(path)
    if not incoming:
        print(t("account_io.import_empty"))
        return 1

    data = yamlconf.read(ACCOUNTS_FILE)
    imported = []
    for name, section in incoming.items():
        provider = plats.get(name)
        if provider is None:
            print("  " + t("account_io.import_skip", platform=name,
                           reason=t("account_io.skip_unknown")))
            continue
        if not isinstance(section, dict):
            print("  " + t("account_io.import_skip", platform=name,
                           reason=t("account_io.skip_shape")))
            continue
        missing = [f["key"] for f in provider.FIELDS
                   if not f.get("optional") and not str(section.get(f["key"]) or "").strip()]
        if missing:
            print("  " + t("account_io.import_skip", platform=name,
                           reason=t("account_io.skip_fields", fields="、".join(missing))))
            continue
        keep = {f["key"]: str(section[f["key"]]).strip() for f in provider.FIELDS
                if str(section.get(f["key"]) or "").strip()}
        if "note" in section:
            keep["note"] = str(section.get("note") or "")
        data[name] = keep
        imported.append(name)

    if not imported:
        print(t("account_io.import_empty"))
        return 1
    yamlconf.write(ACCOUNTS_FILE, data, mode=0o600, header=ACCOUNTS_HEADER)
    print(t("account_io.import_ok", count=len(imported), platforms="、".join(imported)))
    return 0


def export_accounts(folder):
    """--export：把 accounts.yaml 原样拷到目标文件夹，已存在就不覆盖。"""
    data = yamlconf.read(ACCOUNTS_FILE)
    if not data:
        print(t("account_io.export_empty"))
        return 1
    path = os.path.join(folder, os.path.basename(ACCOUNTS_FILE))
    if os.path.exists(path):
        print(t("account_io.export_exists", path=path))
        return 1
    try:
        yamlconf.write(path, data, mode=0o600, header=ACCOUNTS_HEADER)
    except OSError as e:
        print(t("account_io.export_fail", path=path, error=e))
        return 1
    print(t("account_io.export_ok", path=path))
    return 0


def _split_cmd(value):
    """把 EDITOR 这类字符串拆成命令 + 参数；Windows 的反斜杠不能被吃掉。"""
    try:
        parts = shlex.split(value, posix=(os.name != "nt"))
    except ValueError:
        parts = value.split()
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] == '"' else p for p in parts]


def _editor_cmd():
    """当前终端的默认编辑器：先看 VISUAL/EDITOR，再在 PATH 里找常见的。"""
    for key in ("VISUAL", "EDITOR"):
        value = os.environ.get(key, "").strip()
        if value:
            cmd = _split_cmd(value)
            if cmd:
                return cmd
    for name in ("nano", "vim", "vi", "micro", "emacs"):
        found = shutil.which(name)
        if found:
            return [found]
    return None


def _run_editor(path):
    """把终端交给编辑器，编辑完它会退出，我们再读文件。返回 None=没编辑器，False=起不来。"""
    cmd = _editor_cmd()
    if cmd is None:
        return None
    print(t("config.edit_opened", path=path, editor=os.path.basename(cmd[0])))
    try:
        # 不 check：编辑器以非零码退出也算改完了，文件才是准的
        subprocess.run(cmd + [path], check=False)
    except OSError as e:
        print(t("config.edit_fail", path=path, error=e))
        return False
    return True


def _open_file(path):
    """Windows 上没终端编辑器时的退路：交给系统关联的窗口程序。"""
    os.startfile(path)  # noqa: S606 - 只在 Windows 上、只开自己写的配置文件


def show_status():
    """列出 accounts.yaml 里各平台的现状：配了哪些字段、缺什么、备注。"""
    data = yamlconf.read(ACCOUNTS_FILE)
    plats = providers()
    names = [n for n in plats if n in data] + [n for n in data if n not in plats]
    if not names:
        print(t("config.empty", path=ACCOUNTS_FILE))
        return 0

    print(t("config.status_title", path=ACCOUNTS_FILE))
    for name in names:
        provider, section = plats.get(name), data.get(name)
        if provider is None or not isinstance(section, dict):
            print("  " + pad(name, 12) + t("config.status_unknown"))
            continue
        shown = []
        for f in provider.FIELDS:
            value = str(section.get(f["key"]) or "").strip()
            if value:
                shown.append("%s=%s" % (f["key"], mask(value) if f.get("secret") else value))
        missing = [f["key"] for f in provider.FIELDS
                   if not f.get("optional") and not str(section.get(f["key"]) or "").strip()]
        text = " ".join(shown) if shown else t("config.status_empty")
        if missing:
            text += t("config.status_missing", fields="、".join(missing))
        if section.get("note"):
            text += t("config.status_note", note=section["note"])
        print("  " + pad(name, 12) + text)
    return 0


def edit_accounts():
    """--edit：交给当前终端的默认编辑器，改完回来核对一遍。"""
    if not os.path.exists(ACCOUNTS_FILE):
        yamlconf.write(ACCOUNTS_FILE, {}, mode=0o600, header=ACCOUNTS_HEADER)

    opened = _run_editor(ACCOUNTS_FILE)
    if opened is None:
        if os.name != "nt":
            print(t("config.edit_no_editor"))
            return 1
        try:
            _open_file(ACCOUNTS_FILE)
        except OSError as e:
            print(t("config.edit_fail", path=ACCOUNTS_FILE, error=e))
            return 1
        if sys.stdin.isatty():
            try:
                input(t("config.edit_done"))
            except EOFError:
                pass
    elif opened is False:
        return 1
    print()
    return show_status()


# ---------- config 子命令 ----------

def config_parser():
    ap = short_parser("credcheck config", t("config.description"))
    ap.add_argument("--import", dest="import_file", metavar="导入文件",
                    help=t("config.import"))
    ap.add_argument("--export", dest="export_dir", metavar="导出文件夹",
                    help=t("config.export"))
    ap.add_argument("--edit", action="store_true", help=t("config.edit"))
    return ap


def run_config(argv):
    ap = config_parser()
    args = ap.parse_args(argv)
    if not (args.import_file or args.export_dir or args.edit):
        ap.print_help()
        print("\n" + t("config.usage_hint"))
        return 0

    code = 0
    if args.import_file:
        code = import_accounts(args.import_file) or code
    if args.export_dir:
        code = export_accounts(args.export_dir) or code
    if args.edit:
        code = edit_accounts() or code
    return code


def _indent(text):
    for line in str(text).splitlines():
        print("  " + line if line else "")




def _ask_fields(provider, existing=None):
    """逐个字段问一遍；回车沿用旧值。必填项为空返回 None 让上层重来。

    可选字段默认不问（旧配置里有就带上）；带 "ask": True 的可选字段仍然问，
    直接回车跳过，适合 MiniMax 那种「填了才查第二个接口」的参数。
    """
    vals = {}
    for f in provider.FIELDS:
        optional = f.get("optional")
        if optional and not f.get("ask"):
            continue
        key, label = f["key"], t(f["label_key"])
        saved = (existing or {}).get(key) or ""
        tip = t("wizard.keep", masked=mask(saved)) if saved else ""
        try:
            if f.get("secret"):
                raw = getpass.getpass("  %s%s：" % (label, tip)).strip()
            else:
                raw = input("  %s%s：" % (label, tip)).strip()
        except EOFError:
            raise SystemExit("\n" + t("common.canceled") + "\n"
                             + t(provider.SLUG + ".help")) from None
        raw = raw or saved
        if not raw:
            if optional:
                continue
            print("  " + t("wizard.empty", label=label) + "\n")
            return None
        vals[key] = raw

    # 没问到的可选字段，旧配置文件里有就带上
    for f in provider.FIELDS:
        if f.get("optional") and f["key"] not in vals:
            value = (existing or {}).get(f["key"])
            if value:
                vals[f["key"]] = value
    return vals


def setup_wizard(provider, existing=None):
    """首次运行引导：输入凭据 → 验证通过 → 问备注 → 问是否保存。返回 (vals, report)。"""
    print("\n" + t("wizard.intro", title=title_of(provider)))
    _indent(t(provider.SLUG + ".help"))
    if existing:
        first = required_keys(provider)[0]
        print("\n  " + t("wizard.reuse", masked=mask(existing.get(first))))
    print()

    for attempt in range(1, ATTEMPTS + 1):
        vals = _ask_fields(provider, existing)
        if vals is None:
            if attempt < ATTEMPTS:
                print("  " + t("wizard.refill", attempt=attempt, limit=ATTEMPTS) + "\n")
                continue
            raise SystemExit("\n" + t("wizard.incomplete"))

        print("  " + t("wizard.checking"))
        try:
            report = provider.fetch(vals)
        except ApiError as e:
            print("  " + t("wizard.failed", error=e), file=sys.stderr)
            hint = e.hint(hints_of(provider))
            if hint:
                print("  " + t("wizard.hint", hint=hint), file=sys.stderr)
            if attempt < ATTEMPTS:
                print("  " + t("wizard.retry", attempt=attempt, limit=ATTEMPTS) + "\n")
                continue
            raise SystemExit("\n" + t("wizard.give_up")) from None
        print("  " + t("wizard.passed", summary=provider.summary(report)) + "\n")

        try:
            note = input(t("wizard.note")).strip()
        except EOFError:
            note = ""
        try:
            ans = input(t("wizard.save", path=ACCOUNTS_FILE)).strip().lower()
        except EOFError:
            ans = "n"
        if ans in ("", "y", "yes", "是", "1"):
            save_credentials(provider, vals, note)
        vals["note"], vals["missing_note"] = note, False
        return vals, report

    raise SystemExit(t(provider.SLUG + ".help"))


def ask_note_if_missing(provider, creds):
    """旧凭据缺备注时问一次（空备注也算记住）。"""
    if not creds.get("missing_note") or not sys.stdin.isatty():
        return creds
    try:
        note = input("\n" + t("common.note_now")).strip()
    except EOFError:
        return creds
    save_credentials(provider, creds, note)
    creds["note"], creds["missing_note"] = note, False
    return creds


# ---------- 数值 / 文本 ----------

def as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def money(v, currency=""):
    f = as_float(v)
    if f is None:
        return "-"
    s = "{:,.2f}".format(f)
    return ("%s %s" % (currency, s)) if currency else s


def bar(fraction, width=10):
    fraction = max(0.0, min(1.0, fraction))
    n = int(round(fraction * width))
    return "█" * n + "░" * (width - n)


def pad(text, width=9):
    """按终端列宽补空格：中文占两列，标签列才对得齐。"""
    text = str(text)
    used = sum(2 if ord(c) > 0x2E7F else 1 for c in text)
    return text + " " * max(width - used, 1)


def render_report(provider, report, note=""):
    lines = ["", "  %s%s" % (title_of(provider), " · %s" % note if note else "")]
    lines.append("  " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    lines.append(RULE)

    if report.get("错误"):
        lines.append("  " + t("common.failed", error=report["错误"]))
        if report.get("提示"):
            lines.append("  %s" % report["提示"])
        if report.get("帮助"):
            lines.extend("  " + ln if ln else "" for ln in str(report["帮助"]).splitlines())
    else:
        lines.extend(provider.render(report))

    lines.append("")
    print("\n".join(lines))


# ---------- start：可多选的平台清单 ----------

def disp_width(text):
    """终端显示宽度：中文/全角算两列。"""
    return sum(2 if ord(c) > 0x2E7F else 1 for c in str(text))


class DispHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """argparse 按字符数对齐，中文占两列会歪；这里一律按显示宽度算。"""

    def add_argument(self, action):
        """记录最长的参数写法（按显示宽度），并把这条登记进待画的清单。"""
        if action.help is not argparse.SUPPRESS:
            invocations = [self._format_action_invocation(action)]
            for sub in self._iter_indented_subactions(action):
                invocations.append(self._format_action_invocation(sub))
            wid = max(disp_width(item) for item in invocations) + self._current_indent
            self._action_max_length = max(self._action_max_length, wid)
            self._add_item(self._format_action, [action])

    def _split_disp(self, text, width):
        """按显示宽度折行：中文按两列算，连续的英文/符号整块搬，不拦腰截断。"""
        chunks = re.findall(r"[!-~]+|\s+|.", text)
        lines, cur, cur_w = [], "", 0
        for chunk in chunks:
            w = disp_width(chunk)
            if cur and cur_w + w > width:
                lines.append(cur.rstrip())
                cur, cur_w = "", 0
                if chunk.isspace():
                    continue
            cur += chunk
            cur_w += w
        if cur.strip() or not lines:
            lines.append(cur.rstrip())
        return lines

    def _format_action(self, action):
        help_position = min(self._action_max_length + 2, self._max_help_position)
        help_width = max(self._width - help_position, 11)
        action_width = help_position - self._current_indent - 2
        header = self._format_action_invocation(action)
        pad = " " * self._current_indent

        if not action.help:
            return self._join_parts([pad + header + "\n"])

        if disp_width(header) <= action_width:
            head = pad + header + " " * (action_width - disp_width(header) + 2)
            indent_first = 0
        else:
            head = pad + header + "\n"
            indent_first = help_position

        parts = [head]
        if action.help and action.help.strip():
            text = self._expand_help(action)
            if text:
                lines = self._split_disp(text, help_width)
                parts.append(" " * indent_first + lines[0] + "\n")
                for line in lines[1:]:
                    parts.append(" " * help_position + line + "\n")
        elif not head.endswith("\n"):
            parts.append("\n")

        for sub in self._iter_indented_subactions(action):
            parts.append(self._format_action(sub))
        return self._join_parts(parts)


def start_rows(plats, names, configured, picked=None):
    """把清单拼成行：`[o]1 qwen 千问平台......... 已导入`，点线补到同一列。"""
    head = []
    for index, name in enumerate(names, 1):
        box = "[o]" if picked and name in picked else "[ ]"
        head.append("%s%d %s %s " % (box, index, name, title_of(plats[name])))
    column = max(disp_width(item) for item in head) + 2

    rows = []
    for name, item in zip(names, head):
        dots = "." * max(column - disp_width(item), 2)
        status = t("start.imported") if name in configured else t("start.not_imported")
        rows.append("%s%s %s" % (item, dots, status))
    return rows


def _ansi_on():
    """Windows 控制台开一下 VT 转义，光标才能上移重画。"""
    if os.name != "nt":
        return True
    try:
        import ctypes
        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        return bool(ctypes.windll.kernel32.SetConsoleMode(handle, 7))
    except Exception:
        return False


def _read_key():
    """读一个按键，统一返回 up/down/space/enter/quit/interrupt/other。"""
    if os.name == "nt":
        try:
            import msvcrt
        except ImportError:
            return None
        key = msvcrt.getch()
        if key in (b"\x00", b"\xe0"):  # 方向键是两段式
            second = msvcrt.getch().decode(errors="ignore").upper()
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(second, "other")
        return _key_of(key)
    return _read_key_posix()


def _key_of(seq):
    """原始字节转按键名。方向键在 POSIX 上是 ESC [ A/B/C/D，在 Termux 上可能是 ESC O A/B。"""
    if seq in (b"\x1b[A", b"\x1bOA"):
        return "up"
    if seq in (b"\x1b[B", b"\x1bOB"):
        return "down"
    if seq in (b"\x1b[C", b"\x1bOC"):
        return "right"
    if seq in (b"\x1b[D", b"\x1bOD"):
        return "left"
    if seq.startswith(b"\x1b"):
        return "other"
    if seq in (b"\r", b"\n"):
        return "enter"
    if seq == b" ":
        return "space"
    if seq in (b"q", b"Q"):
        return "quit"
    if seq in (b"\x03", b"\x04"):
        return "interrupt"
    if seq == b"k":
        return "up"
    if seq == b"j":
        return "down"
    if len(seq) == 1 and 0x31 <= seq[0] <= 0x39:  # 1~9 直接选
        return "digit" + chr(seq[0])
    return "other"


def _read_key_posix():
    """类 Unix（含 Termux）：临时切原始模式读一个键，ESC 后面把转义序列补齐。"""
    if not sys.stdin.isatty():
        return None
    try:
        import select
        import termios
        import tty
    except ImportError:
        return None

    fd = sys.stdin.fileno()
    try:
        old = termios.tcgetattr(fd)
    except Exception:
        return None
    try:
        tty.setraw(fd)
        seq = os.read(fd, 1)
        # 方向键：ESC 后面还有 [ 或 O 加一个字母，稍等一小会儿再读
        while len(seq) < 3 and select.select([fd], [], [], 0.05)[0]:
            seq += os.read(fd, 1)
    except Exception:
        return None
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        except Exception:
            pass
    return _key_of(seq)


def _repaint(lines, previous):
    """把上一次画的几行擦掉重画：光标上移、逐行清空。"""
    if previous:
        sys.stdout.write("\x1b[%dA" % previous)
    for line in lines:
        sys.stdout.write("\x1b[2K" + line + "\n")
    sys.stdout.flush()


def _pick_by_text(plats, names, configured):
    """没有键盘可用时的退路：打印清单，按序号输入。"""
    rows = start_rows(plats, names, configured, picked=None)
    print("  " + t("start.intro"))
    for row in rows:
        print("  " + row)
    try:
        raw = input("\n  " + t("start.prompt")).strip()
    except EOFError:
        return []
    if not raw:
        return []
    picked = []
    for part in raw.replace(",", " ").split():
        if not part.isdigit() or not 1 <= int(part) <= len(names):
            print("  " + t("start.bad_input", input=part))
            return []
        picked.append(names[int(part) - 1])
    return picked


def _toggle(picked, name):
    """同一个平台再按一次就取消。"""
    if name in picked:
        picked.remove(name)
    else:
        picked.append(name)


def start_selector():
    """交互多选：空格选中/取消，↑↓ 移动，数字直接选，回车开始查，q 退出。"""
    plats = providers()
    names = list(plats)
    configured = [n for n in names if load_credentials(plats[n])]

    if not sys.stdin.isatty() or not _ansi_on():
        return _pick_by_text(plats, names, configured)

    picked, cursor, drawn = [], 0, 0
    while True:
        body = start_rows(plats, names, configured, picked)
        lines = ["", "  " + t("start.intro"), ""]
        for index, row in enumerate(body):
            if index == cursor:
                row = "\x1b[7m" + row + "\x1b[0m"
            lines.append("  " + row)
        lines.append("")
        lines.append("  " + t("start.hint"))

        if drawn:
            _repaint(lines, drawn)
        else:
            for line in lines:
                sys.stdout.write(line + "\n")
            sys.stdout.flush()
        drawn = len(lines)

        key = _read_key()
        if key is None:
            return _pick_by_text(plats, names, configured)
        if key in ("quit", "interrupt"):
            print()
            return []
        if key == "up" or key == "left":
            cursor = (cursor - 1) % len(names)
        elif key == "down" or key == "right":
            cursor = (cursor + 1) % len(names)
        elif key == "space":
            _toggle(picked, names[cursor])
        elif key.startswith("digit"):
            index = int(key[5:]) - 1
            if 0 <= index < len(names):
                cursor = index
                _toggle(picked, names[index])
        elif key == "enter":
            print()
            return [n for n in names if n in picked]


def run_start():
    picked = start_selector()
    if not picked:
        print(t("start.none_selected"))
        return 0
    return run_queries(picked, providers())


# ---------- 入口 ----------

def platform_list_text(plats, names):
    """平台列表：名字、中文标题各按显示宽度对齐，最后跟官网地址，一行一个。"""
    name_w = max(disp_width(name) for name in names + ["all"]) + 2
    title_w = max(disp_width(title_of(plats[name])) for name in names) + 2

    rows = [t("cli.platforms_heading")]
    for name in names:
        title = title_of(plats[name])
        row = ("  " + name + " " * (name_w - disp_width(name))
               + title + " " * (title_w - disp_width(title))
               + getattr(plats[name], "SITE", ""))
        rows.append(row.rstrip())
    rows.append("  all" + " " * (name_w - 3) + t("cli.all_title"))
    return "\n".join(rows)


def help_epilog(plats, names):
    """帮助末尾：平台列表、快捷入口、配置选项、配置目录，一段一块。"""
    blocks = [platform_list_text(plats, names)]
    for heading, body in (("cli.start_heading", "cli.start_help"),
                          ("cli.config_heading", "cli.config_help")):
        lines = [t(heading)]
        for item in t(body).splitlines():
            if item.strip():
                lines.append("  " + item.strip())
        blocks.append("\n".join(lines))
    blocks.append(t("cli.config_dir_heading") + "\n"
                  + "  " + t("cli.config_dir_line", path=CONFIG_DIR))
    return "\n\n".join(blocks)


def _localize_heads(ap):
    """把 argparse 自带的表头换成中文（拿不到内部对象就算了，不影响功能）。"""
    for attr, key in (("_positionals", "cli.head_positional"),
                      ("_optionals", "cli.head_options")):
        group = getattr(ap, attr, None)
        if group is not None:
            group.title = t(key)


def short_parser(prog, description, epilog=None):
    """小号 parser：-h 文案走 yaml，参数/选项表头是中文。"""
    ap = argparse.ArgumentParser(prog=prog, add_help=False,
                                 description=description,
                                 epilog=epilog,
                                 formatter_class=DispHelpFormatter)
    _localize_heads(ap)
    ap.add_argument("-h", "--help", action="help", help=t("cli.help_flag"))
    return ap


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # 先认子命令：config 只动配置文件，start 走交互清单，都不查接口以外的东西
    if argv and argv[0] == "config":
        return run_config(argv[1:])
    if argv and argv[0] == "start":
        return run_start()
    if argv and argv[0] == "update":
        from .update import run_update
        return run_update(argv[1:])
    # 旧写法直接说清楚挪到哪了，表里别再混用
    for arg in argv:
        if arg in ("--import", "--export"):
            print(t("config.moved") + " " + t("config.usage_hint"))
            return 2

    plats = providers()
    names = list(plats)
    ap = short_parser("credcheck", t("cli.description"), epilog=help_epilog(plats, names))
    ap.add_argument("provider", nargs="?", default=None, metavar="平台",
                    help=t("cli.provider"))
    ap.add_argument("--json", action="store_true", help=t("cli.json"))
    ap.add_argument("--reset", action="store_true", help=t("cli.reset"))
    ap.add_argument("-a", "--all", dest="all_platforms", action="store_true",
                    help=t("cli.all"))
    args = ap.parse_args(argv)

    # 平台名自己校验：argparse 的英文报错会把整串平台名糊在终端上
    if args.provider and args.provider not in names + ["all"]:
        print(t("cli.bad_platform", input=args.provider), file=sys.stderr)
        return 2

    configured = [n for n in names if load_credentials(plats[n])]
    if args.provider == "all" or args.all_platforms:
        # all 平台名或 -a/--all：所有已经配好凭据的
        targets = configured
    elif args.provider:
        targets = [args.provider]
    else:
        # 不带参数：先按上次查过的来；没有记录（或记录里的平台没了凭据）就退回全部已配置
        targets = [n for n in load_last() if n in configured]
        if not targets:
            targets = configured
    if not targets:
        ap.print_help()
        print("\n" + t("cli.none_configured", prog=ap.prog))
        return 0

    return run_queries(targets, plats, as_json=args.json, reset=args.reset)


def run_queries(targets, plats, as_json=False, reset=False):
    """按顺序查这些平台，打印结果，顺手记下"上次查过的"。"""
    results = []
    for name in targets:
        p = plats[name]

        if reset and drop_credentials(p):
            print(t("common.cleared", path=ACCOUNTS_FILE))

        creds = load_credentials(p)
        report = None
        if creds is None:
            if not sys.stdin.isatty():
                results.append((p, {"错误": t("common.no_creds"),
                                    "帮助": t(p.SLUG + ".help")}, ""))
                continue
            creds, report = setup_wizard(p)

        if report is None:
            creds = ask_note_if_missing(p, creds)
            try:
                report = p.fetch(creds)
            except ApiError as e:
                report = {"错误": str(e)}
                hint = e.hint(hints_of(p))
                if hint:
                    report["提示"] = hint
        results.append((p, report, creds.get("note") or ""))

    if as_json:
        if len(results) == 1:
            p, report, note = results[0]
            payload = {"备注": note, **report} if note else dict(report)
        else:
            payload = {title_of(p): ({"备注": note, **report} if note else dict(report))
                       for p, report, note in results}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for p, report, note in results:
            render_report(p, report, note)

    save_last([p.SLUG for p, _report, _note in results])
    return 1 if results and all(r.get("错误") for _, r, _ in results) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n" + t("common.canceled"))
        sys.exit(130)
