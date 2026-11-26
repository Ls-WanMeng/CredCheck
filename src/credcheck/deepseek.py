#!/usr/bin/env python3
"""DeepSeek 账号余额：GET /user/balance（Bearer）。返回余额、赠金、充值三项。"""
from .main import RULE, ApiError, get_json, money
from .messages import get as t

SLUG = "deepseek"
SITE = "https://platform.deepseek.com"
FIELDS = [
    {"key": "api_key", "label_key": "deepseek.field.api_key", "secret": True},
]

URL = "https://api.deepseek.com/user/balance"


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)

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
