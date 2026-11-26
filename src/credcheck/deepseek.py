#!/usr/bin/env python3
"""DeepSeek 账号余额查询：官方 GET /user/balance（Bearer 认证）。

DeepSeek 只有余额这一个公开额度接口，没有账单/卡券，所以报告结构比千问简单。
"""
import json
import ssl
import urllib.error
import urllib.request

from .main import RULE, ApiError, money

TITLE = "DeepSeek"
CRED_FILE = "deepseek_api_key.json"
FIELDS = [
    {"key": "api_key", "label": "API Key（输入时不显示）",
     "env": "DEEPSEEK_API_KEY", "secret": True},
]
HELP = """这里要的是 DeepSeek 开放平台的 API Key（sk- 开头，不是千问那个 AccessKey）
申请地址：https://platform.deepseek.com/api_keys
余额接口：GET https://api.deepseek.com/user/balance"""

HINTS = {
    "authentication_error": "API Key 无效或已删除：到 platform.deepseek.com 重新建一个。",
    "401": "API Key 无效或已删除：到 platform.deepseek.com 重新建一个。",
    "insufficient_balance": "余额不足，接口被拒。",
    "402": "余额不足，接口被拒。",
    "invalid_parameters": "请求参数不对，可能是 Key 里混进了空格或换行。",
    "rate_limit": "请求太频繁，稍等一会儿再试。",
    "429": "请求太频繁，稍等一会儿再试。",
    "server_error": "DeepSeek 服务端出错，过会儿再试。",
}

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
    return "余额 %s（赠金 %s / 充值 %s）" % (
        money(first.get("总余额"), cur),
        money(first.get("赠金"), cur),
        money(first.get("充值"), cur))


# ---------- 渲染 ----------

def render(rep):
    lines = []
    rows = rep.get("余额") or []
    if not rows:
        lines.append("  余额    接口没返回 balance_infos（账号可能还没开通）")
    for b in rows:
        cur = b["币种"]
        lines.append("  余额   %s" % money(b["总余额"], cur))
        lines.append("   赠金   %s" % money(b["赠金"], cur))
        lines.append("   充值   %s" % money(b["充值"], cur))

    lines.append(RULE)
    lines.append("  状态   %s" % ("有余额，可正常调用"
                                if rep.get("可用") else "余额为 0，调用会被拒"))
    return lines
