#!/usr/bin/env python3
"""阶跃星辰 StepFun：GET /v1/accounts，返回可用余额、累计充值、累计赠送。"""
import json

from .main import RULE, ApiError, as_float, get_json, money, pad
from .messages import get as t

SLUG = "stepfun"
SITE = "https://platform.stepfun.com"
FIELDS = [
    {"key": "api_key", "label_key": "stepfun.field.api_key", "secret": True},
]
URL = "https://api.stepfun.com/v1/accounts"
CUR = "CNY"


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)
    if "balance" not in d:
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    return {"账户": {
        "类型": d.get("type") or "",
        "可用": d.get("balance"),
        "累计充值": d.get("total_cash_balance"),
        "累计赠送": d.get("total_voucher_balance"),
    }}


def summary(rep):
    acc = rep.get("账户") or {}
    return t("stepfun.summary", balance=money(acc.get("可用"), CUR))


def _l(key):
    return t("stepfun.label." + key)


def render(rep):
    acc = rep.get("账户") or {}
    kind = {"prepaid": _l("prepaid"), "postpaid": _l("postpaid")}.get(
        str(acc.get("类型")), str(acc.get("类型") or "-"))
    lines = [
        "  " + pad(_l("type")) + kind,
        "  " + pad(_l("balance")) + money(acc.get("可用"), CUR),
        "  " + pad(_l("cash")) + money(acc.get("累计充值"), CUR),
        "  " + pad(_l("voucher")) + money(acc.get("累计赠送"), CUR),
    ]
    lines.append(RULE)
    usable = (as_float(acc.get("可用")) or 0) > 0
    lines.append("  " + pad(_l("status")) + (_l("usable") if usable else _l("not_usable")))
    return lines
