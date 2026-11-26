#!/usr/bin/env python3
"""OpenRouter：GET /api/v1/credits（要 Management Key），余额 = total_credits - total_usage。"""
import json

from .main import RULE, ApiError, as_float, get_json, money, pad
from .messages import get as t

SLUG = "openrouter"
SITE = "https://openrouter.ai"
FIELDS = [
    {"key": "api_key", "label_key": "openrouter.field.api_key", "secret": True},
]
URL = "https://openrouter.ai/api/v1/credits"
CUR = "USD"


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)
    data = d.get("data")
    if not isinstance(data, dict):
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    total = as_float(data.get("total_credits"))
    used = as_float(data.get("total_usage"))
    if total is None or used is None:
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    return {"余额": {"可用": round(total - used, 4),
                     "已购": total, "已用": used}}


def summary(rep):
    bal = rep.get("余额") or {}
    return t("openrouter.summary",
             balance=money(bal.get("可用"), CUR),
             credits=money(bal.get("已购"), CUR),
             usage=money(bal.get("已用"), CUR))


def _l(key):
    return t("openrouter.label." + key)


def render(rep):
    bal = rep.get("余额") or {}
    lines = [
        "  " + pad(_l("balance")) + money(bal.get("可用"), CUR),
        "  " + pad(_l("credits")) + money(bal.get("已购"), CUR),
        "  " + pad(_l("usage")) + money(bal.get("已用"), CUR),
    ]
    lines.append(RULE)
    usable = (as_float(bal.get("可用")) or 0) > 0
    lines.append("  " + pad(_l("status")) + (_l("usable") if usable else _l("not_usable")))
    return lines
