#!/usr/bin/env python3
"""硅基流动 SiliconFlow：GET /v1/user/info，总余额 = 充值余额 + 赠送余额。"""
import json

from .main import RULE, ApiError, as_float, get_json, money, pad
from .messages import get as t

SLUG = "siliconflow"
SITE = "https://cloud.siliconflow.cn"
FIELDS = [
    {"key": "api_key", "label_key": "siliconflow.field.api_key", "secret": True},
]
URL = "https://api.siliconflow.cn/v1/user/info"
CUR = "CNY"


def fetch(values):
    d = get_json(URL, values["api_key"])
    if not isinstance(d, dict):
        raise ApiError(str(d), 0)
    if str(d.get("code")) not in ("20000",) or d.get("status") is False:
        raise ApiError(json.dumps(d, ensure_ascii=False), 0)
    data = d.get("data") or {}
    return {"余额": {
        "可用": data.get("totalBalance"),
        "充值": data.get("chargeBalance"),
        "赠送": data.get("balance"),
    }}


def summary(rep):
    bal = rep.get("余额") or {}
    return t("siliconflow.summary",
             total=money(bal.get("可用"), CUR),
             charge=money(bal.get("充值"), CUR),
             gift=money(bal.get("赠送"), CUR))


def _l(key):
    return t("siliconflow.label." + key)


def render(rep):
    bal = rep.get("余额") or {}
    lines = [
        "  " + pad(_l("balance")) + money(bal.get("可用"), CUR),
        "  " + pad(_l("charge")) + money(bal.get("充值"), CUR),
        "  " + pad(_l("gift")) + money(bal.get("赠送"), CUR),
    ]
    lines.append(RULE)
    usable = (as_float(bal.get("可用")) or 0) > 0
    lines.append("  " + pad(_l("status")) + (_l("usable") if usable else _l("not_usable")))
    return lines
