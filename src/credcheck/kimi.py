#!/usr/bin/env python3
"""Kimi（Moonshot）余额：GET /v1/users/me/balance，把可用/代金券/现金分开看。"""
import json

from .main import RULE, ApiError, as_float, get_json, money, pad
from .messages import get as t

SLUG = "kimi"
SITE = "https://platform.moonshot.cn"
FIELDS = [
    {"key": "api_key", "label_key": "kimi.field.api_key", "secret": True},
]
URL = "https://api.moonshot.cn/v1/users/me/balance"
CUR = "CNY"


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)
    if d.get("code") not in (None, 0) or d.get("status") is False:
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    data = d.get("data") or {}
    return {"余额": {
        "可用": data.get("available_balance"),
        "代金券": data.get("voucher_balance"),
        "现金": data.get("cash_balance"),
    }}


def summary(rep):
    bal = rep.get("余额") or {}
    return t("kimi.summary", amount=money(bal.get("可用"), CUR))


def _l(key):
    return t("kimi.label." + key)


def render(rep):
    bal = rep.get("余额") or {}
    lines = [
        "  " + pad(_l("balance")) + money(bal.get("可用"), CUR),
        "  " + pad(_l("voucher")) + money(bal.get("代金券"), CUR),
        "  " + pad(_l("cash")) + money(bal.get("现金"), CUR),
    ]
    lines.append(RULE)
    usable = (as_float(bal.get("可用")) or 0) > 0
    lines.append("  " + pad(_l("status")) + (_l("usable") if usable else _l("not_usable")))
    return lines
