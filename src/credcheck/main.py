#!/usr/bin/env python3
"""credcheck 主程序：命令行入口、凭据存取、终端渲染框架。

平台模块（qwen.py / deepseek.py）只负责自己的接口，向这里暴露约定好的几个名字：

    TITLE        终端里显示的平台名
    CRED_FILE    凭据文件名（放在 CredCheck-config/ 下）
    FIELDS       凭据字段清单，元素形如
                 {"key": "ak", "label": "AccessKey ID",
                  "env": "XXX_ACCESS_KEY_ID", "secret": True, "optional": False}
                 secret 表示输入时不回显，optional 表示缺了也能用
    HELP         缺凭据时给人看的说明（申请地址等）
    HINTS        可选：{错误码前缀: 人话提示}，签名/权限类错误对号入座
    fetch(vals)  取数，返回报告 dict；关键项失败要抛 ApiError
    summary(rep) 一句话结论，向导验证通过时打印
    render(rep)  把报告转成终端文本行（标题行和分隔线由本模块加）

参数解析、向导、脱敏、格式化都在本模块，平台模块不再各写一套。
"""
import argparse
import getpass
import json
import os
import sys
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(SCRIPT_DIR, "CredCheck-config")
RULE = "  " + "─" * 36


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

def providers():
    """延迟导入：平台模块反过来 from .main import，这时本模块已经装配好了。"""
    from . import deepseek, qwen
    return {"qwen": qwen, "deepseek": deepseek}


# ---------- 凭据 ----------

def cred_path(provider):
    return os.path.join(CONFIG_DIR, provider.CRED_FILE)


def _read_json(path):
    """用 utf-8-sig 打开：手工编辑过的配置文件常带 BOM，别让它把凭据读没了。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            conf = json.load(f)
        return conf if isinstance(conf, dict) else {}
    except (OSError, ValueError):
        return {}


def required_keys(provider):
    return [f["key"] for f in provider.FIELDS if not f.get("optional")]


def load_credentials(provider):
    """环境变量 > 配置文件。凑不齐必填项就返回 None。"""
    vals = {}
    for f in provider.FIELDS:
        env = f.get("env")
        if env and os.environ.get(env):
            vals[f["key"]] = os.environ[env]

    path = cred_path(provider)
    conf = _read_json(path) if os.path.exists(path) else {}
    for f in provider.FIELDS:
        if not vals.get(f["key"]) and conf.get(f["key"]):
            vals[f["key"]] = conf[f["key"]]
    if not all(vals.get(k) for k in required_keys(provider)):
        return None

    vals["note"] = conf.get("note") or ""
    # 老版本存的凭据没备注字段，回头问一次
    vals["missing_note"] = bool(conf) and "note" not in conf
    return vals


def save_credentials(provider, vals, note=None):
    path = cred_path(provider)
    os.makedirs(CONFIG_DIR, exist_ok=True)
    conf = {f["key"]: vals[f["key"]] for f in provider.FIELDS if vals.get(f["key"])}
    if note is not None:
        conf["note"] = note
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(conf, f, indent=2)
        f.write("\n")
    os.chmod(path, 0o600)
    print("已保存到 %s（权限 600）" % path)


def mask(token):
    token = str(token or "")
    return "****" if len(token) < 9 else "%s****%s" % (token[:4], token[-4:])


def _indent(text):
    for line in str(text).splitlines():
        print("  " + line if line else "")


def _ask_fields(provider, existing=None):
    """逐个字段问一遍；回车沿用旧值。必填项为空返回 None 让上层重来。"""
    vals = {}
    for f in provider.FIELDS:
        if f.get("optional"):
            continue
        key, label = f["key"], f["label"]
        saved = (existing or {}).get(key) or ""
        tip = "（回车沿用 %s）" % mask(saved) if saved else ""
        try:
            if f.get("secret"):
                raw = getpass.getpass("  %s%s：" % (label, tip)).strip()
            else:
                raw = input("  %s%s：" % (label, tip)).strip()
        except EOFError:
            raise SystemExit("\n已取消。\n" + str(provider.HELP)) from None
        raw = raw or saved
        if not raw:
            print("  %s 不能为空\n" % label)
            return None
        vals[key] = raw

    # 可选字段不问，能捡到旧值或环境变量就带上
    for f in provider.FIELDS:
        if f.get("optional"):
            v = (existing or {}).get(f["key"]) or os.environ.get(f.get("env") or "") or ""
            if v:
                vals[f["key"]] = v
    return vals


def setup_wizard(provider, existing=None):
    """首次运行引导：输入凭据 → 验证通过 → 问备注 → 问是否保存。返回 (vals, report)。"""
    print("\n%s 需要一对凭据" % provider.TITLE)
    _indent(provider.HELP)
    if existing:
        print("\n  已保存 %s，回车即可沿用" % mask(existing.get(required_keys(provider)[0])))
    print()

    for attempt in range(1, 4):
        vals = _ask_fields(provider, existing)
        if vals is None:
            if attempt < 3:
                print("  再填一次（%d/3）。\n" % attempt)
                continue
            raise SystemExit("\n字段没填全，先看上面说明再来。")

        print("  正在验证…")
        try:
            report = provider.fetch(vals)
        except ApiError as e:
            print("  验证失败：%s" % e, file=sys.stderr)
            hint = e.hint(getattr(provider, "HINTS", None))
            if hint:
                print("  提示：%s" % hint, file=sys.stderr)
            if attempt < 3:
                print("  再试一次（%d/3）。\n" % attempt)
                continue
            raise SystemExit("\n三次都没通过，先确认凭据和权限再运行。") from None
        print("  验证通过：%s\n" % provider.summary(report))

        try:
            note = input("给这个账户加个备注（可留空，如「学生号」）：").strip()
        except EOFError:
            note = ""
        try:
            ans = input("保存到 %s 以便下次免输？[Y/n] " % cred_path(provider)).strip().lower()
        except EOFError:
            ans = "n"
        if ans in ("", "y", "yes", "是", "1"):
            save_credentials(provider, vals, note)
        vals["note"], vals["missing_note"] = note, False
        return vals, report

    raise SystemExit(str(provider.HELP))


def ask_note_if_missing(provider, creds):
    """旧凭据缺备注时问一次（空备注也算记住）。"""
    if not creds.get("missing_note") or not sys.stdin.isatty():
        return creds
    try:
        note = input("\n给这个账户加个备注（可留空，回车跳过）：").strip()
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


def render_report(provider, report, note=""):
    lines = ["", "  %s%s" % (provider.TITLE, " · %s" % note if note else "")]
    lines.append("  " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    lines.append(RULE)

    if report.get("错误"):
        lines.append("  查询失败：%s" % report["错误"])
        if report.get("提示"):
            lines.append("  %s" % report["提示"])
        if report.get("帮助"):
            lines.extend("  " + ln if ln else "" for ln in str(report["帮助"]).splitlines())
    else:
        lines.extend(provider.render(report))

    lines.append("")
    print("\n".join(lines))


# ---------- 入口 ----------

def main(argv=None):
    plats = providers()
    names = list(plats)
    ap = argparse.ArgumentParser(
        prog="credcheck",
        description="终端查看各平台账号余额：%s" % "、".join(names))
    ap.add_argument("provider", nargs="?", default=None, choices=names + ["all"],
                    help="平台名；省略就拉取所有已经配好凭据的平台")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--reset", action="store_true", help="忘掉已保存的凭据，重新输入")
    args = ap.parse_args(argv)

    # 不指定平台：只拉已经有凭据的，一个都没有就打印帮助
    if args.provider in (None, "all"):
        targets = [n for n in names if load_credentials(plats[n])]
        if not targets:
            ap.print_help()
            print("\n还没有任何平台的凭据，单独跑一个平台按提示录入，例如：%s deepseek" % ap.prog)
            return 0
    else:
        targets = [args.provider]

    results = []
    for name in targets:
        p = plats[name]

        if args.reset:
            path = cred_path(p)
            if os.path.exists(path):
                os.remove(path)
                print("已清除 %s" % path)

        creds = load_credentials(p)
        report = None
        if creds is None:
            if not sys.stdin.isatty():
                results.append((p, {"错误": "缺少凭据", "帮助": p.HELP}, ""))
                continue
            creds, report = setup_wizard(p)

        if report is None:
            creds = ask_note_if_missing(p, creds)
            try:
                report = p.fetch(creds)
            except ApiError as e:
                report = {"错误": str(e)}
                hint = e.hint(getattr(p, "HINTS", None))
                if hint:
                    report["提示"] = hint
        results.append((p, report, creds.get("note") or ""))

    if args.json:
        if len(results) == 1:
            p, report, note = results[0]
            payload = {"备注": note, **report} if note else dict(report)
        else:
            payload = {p.TITLE: ({"备注": note, **report} if note else dict(report))
                       for p, report, note in results}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for p, report, note in results:
            render_report(p, report, note)

    return 1 if results and all(r.get("错误") for _, r, _ in results) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(130)
