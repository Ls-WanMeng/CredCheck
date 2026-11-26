#!/usr/bin/env python3
"""DeepSeek 账号余额查询：官方 GET /user/balance（Bearer 认证）。

DeepSeek 只有余额这一个公开额度接口，没有账单/卡券，所以报告结构比千问简单。
"""
import json
import ssl
import urllib.error
import urllib.request

from .main import RULE, ApiError, money
from .messages import get as t

SLUG = "deepseek"
FIELDS = [
    {"key": "api_key", "label_key": "deepseek.field.api_key", "secret": True},
]

URL = "https://api.deepseek.com/user/balance"


# ---------- 请求 ----------

def call(api_key, timeout=20):
    """查余额，返回解析后的 JSON；失败抛 ApiError。"""
    req = urllib.request.Request(
        URL,
        headers={"Authorization": "Bearer " + api_key, "Accept": "application/json"},
        method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl.create_default_context()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise ApiError(e.read().decode("utf-8", "replace"), e.code) from None
    except urllib.error.URLError as e:
        raise SystemExit("网络不通：%s" % e.reason) from None
    try:
        return json.loads(raw)
    except ValueError:
        raise ApiError(raw, 0) from None


# ---------- 取数 ----------

def fetch(values):
    d = call(values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)

    rows = []
    for it in d.get("balance_infos") or []:
        rows.append({
            "币种": it.get("currency") or "",
            "总余额": it.get("total_balance"),
            "赠金": it.get("granted_balance"),
            "充值": it.get("topped_up_balance"),
        })
    return {"可用": bool(d.get("is_available")), "余额": rows}


def summary(rep):
    rows = rep.get("余额") or [{}]
    first = rows[0]
    cur = first.get("币种") or ""
    return t("deepseek.summary",
             total=money(first.get("总余额"), cur),
             granted=money(first.get("赠金"), cur),
             topped=money(first.get("充值"), cur))


# ---------- 渲染 ----------

def _l(key):
    return t("deepseek.label." + key)


def render(rep):
    lines = []
    rows = rep.get("余额") or []
    if not rows:
        lines.append("  %s    %s" % (_l("balance"), _l("no_info")))
    for b in rows:
        cur = b["币种"]
        lines.append("  %s   %s" % (_l("balance"), money(b["总余额"], cur)))
        lines.append("   %s   %s" % (_l("granted"), money(b["赠金"], cur)))
        lines.append("   %s   %s" % (_l("topped"), money(b["充值"], cur)))

    lines.append(RULE)
    lines.append("  %s   %s" % (_l("status"),
                               _l("usable") if rep.get("可用") else _l("not_usable")))
    return lines
