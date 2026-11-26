#!/usr/bin/env python3
"""Novita AI：GET /openapi/v1/billing/balance/detail，返回值单位是 1/10000 美元。"""
import json

from .main import RULE, ApiError, as_float, get_json, money, pad
from .messages import get as t

SLUG = "novita"
SITE = "https://novita.ai"
FIELDS = [
    {"key": "api_key", "label_key": "novita.field.api_key", "secret": True},
]
URL = "https://api.novita.ai/openapi/v1/billing/balance/detail"
CUR = "USD"
UNIT = 10000.0


def _usd(value):
    """接口给的是万分之一美元，换成美元。"""
    number = as_float(value)
    return None if number is None else round(number / UNIT, 4)


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)
    if "availableBalance" not in d:
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    return {"余额": {
        "可用": _usd(d.get("availableBalance")),
        "现金": _usd(d.get("cashBalance")),
        "授信": _usd(d.get("creditLimit")),
        "待扣": _usd(d.get("pendingCharges")),
        "欠费": _usd(d.get("outstandingInvoices")),
    }}


def summary(rep):
    bal = rep.get("余额") or {}
    return t("novita.summary", amount=money(bal.get("可用"), CUR))


def _l(key):
    return t("novita.label." + key)


def render(rep):
    bal = rep.get("余额") or {}
    lines = [
        "  " + pad(_l("balance")) + money(bal.get("可用"), CUR),
        "  " + pad(_l("cash")) + money(bal.get("现金"), CUR),
        "  " + pad(_l("credit")) + money(bal.get("授信"), CUR),
        "  " + pad(_l("pending")) + money(bal.get("待扣"), CUR),
        "  " + pad(_l("invoice")) + money(bal.get("欠费"), CUR),
    ]
    lines.append(RULE)
    usable = (as_float(bal.get("可用")) or 0) > 0
    lines.append("  " + pad(_l("status")) + (_l("usable") if usable else _l("not_usable")))
    return lines
