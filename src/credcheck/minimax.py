#!/usr/bin/env python3
"""MiniMax：按量与套餐两套额度，分开查、分开报错。

按量余额：GET https://api.minimaxi.com/v1/account/balance（要 Admin API Key）
套餐余量：GET https://www.minimaxi.com/v1/token_plan/remains（订阅 Key）
两种 Key 不通用，所以节点里可以各填一个，填了哪个就查哪个。
套餐余量的返回结构官方没写死，这里摊平成「路径 值」先展示出来。
"""
import json

from .main import RULE, ApiError, get_json, money, pad
from .messages import get as t

SLUG = "minimax"
SITE = "https://platform.minimaxi.com"
FIELDS = [
    {"key": "api_key", "label_key": "minimax.field.api_key", "secret": True,
     "optional": True, "ask": True},
    {"key": "plan_key", "label_key": "minimax.field.plan_key", "secret": True,
     "optional": True, "ask": True},
]
URL_PAY = "https://api.minimaxi.com/v1/account/balance"
URL_PLAN = "https://www.minimaxi.com/v1/token_plan/remains"
CUR = "CNY"


def _check(d):
    """MiniMax 有时把错误塞在 base_resp 里，HTTP 还是 200。"""
    if isinstance(d, dict):
        base = d.get("base_resp")
        if isinstance(base, dict):
            code = base.get("status_code")
            if code not in (None, 0, "0"):
                raise ApiError(json.dumps({"Code": str(code),
                                           "Message": base.get("status_msg") or ""},
                                          ensure_ascii=False), 0)
    return d


def _walk(node, prefix="", depth=0):
    """把返回体摊平成 [(路径, 值)]，结构不认识也能先看到数字。"""
    out = []
    if depth > 3:
        return out
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "base_resp":
                continue
            out.extend(_walk(value, "%s%s." % (prefix, key), depth + 1))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            out.extend(_walk(value, "%s[%d]." % (prefix.rstrip("."), index), depth + 1))
    elif node is not None:
        out.append((prefix.rstrip("."), node))
    return out


def _pick_balance(node):
    """余额字段在不同版本里叫法不一，挨个试。"""
    if isinstance(node, dict):
        for key in ("account_balance", "balance", "cash_balance", "total_balance"):
            if key in node:
                return node[key]
        for key in ("data", "account"):
            inner = node.get(key)
            if isinstance(inner, dict):
                found = _pick_balance(inner)
                if found is not None:
                    return found
    return None


def fetch(values):
    rep, errors = {}, []

    api_key = values.get("api_key")
    if api_key:
        try:
            d = _check(get_json(URL_PAY, api_key))
            rep["按量"] = {"余额": _pick_balance(d), "条目": _walk(d)[:8]}
        except ApiError as e:
            rep["按量"] = {"错误": str(e)}
            errors.append(e)
    else:
        rep["按量"] = {"错误": t("minimax.no_api_key")}

    plan_key = values.get("plan_key")
    if plan_key:
        try:
            d = _check(get_json(URL_PLAN, plan_key))
            rep["套餐"] = {"条目": _walk(d)[:12]}
        except ApiError as e:
            rep["套餐"] = {"错误": str(e)}
            errors.append(e)
    else:
        rep["套餐"] = {"错误": t("minimax.no_plan_key")}

    # 两边都失败才算这个平台没配好；错误码原样上抛，好让提示表能匹配
    if "错误" in rep["按量"] and "错误" in rep["套餐"]:
        if errors:
            raise errors[0]
        raise ApiError(json.dumps({"Code": "NoKey", "Message": t("minimax.summary_fail")},
                                  ensure_ascii=False), 0)
    return rep


def summary(rep):
    pay = rep.get("按量") or {}
    plan = rep.get("套餐") or {}
    if "错误" not in pay:
        return t("minimax.summary_pay", amount=money(pay.get("余额"), CUR))
    if "错误" not in plan:
        return t("minimax.summary_plan", count=len(plan.get("条目") or []))
    return t("minimax.summary_fail")


def _l(key):
    return t("minimax.label." + key)


def _dump(lines, items, limit):
    for path, value in items[:limit]:
        if path:
            lines.append("    " + pad(str(path), 30) + str(value))


def render(rep):
    lines = []
    pay = rep.get("按量") or {}
    if "错误" in pay:
        lines.append("  " + pad(_l("pay")) + t("common.failed", error=pay["错误"]))
    else:
        lines.append("  " + pad(_l("pay")) + money(pay.get("余额"), CUR))
        _dump(lines, pay.get("条目") or [], 6)

    lines.append(RULE)
    plan = rep.get("套餐") or {}
    if "错误" in plan:
        lines.append("  " + pad(_l("plan")) + t("common.failed", error=plan["错误"]))
    else:
        items = plan.get("条目") or []
        lines.append("  " + pad(_l("plan")) + t("minimax.plan_count", count=len(items)))
        _dump(lines, items, 10)
    return lines
