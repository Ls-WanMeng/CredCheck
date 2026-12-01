#!/usr/bin/env python3
"""中国电信天翼AI开放平台 · 星辰 MaaS：查现金余额与各模型免费额度。

两个接口都要 cookie 会话（浏览器登录 console.teleai.com.cn 后，F12 →
Application → Cookies 整条复制）：

1. POST /teleai-api/consoleDashboard/getBalance，空 JSON {}，data 直接是现金余额
2. POST /teleai-api/maas-model-center/models/market/page，空 JSON {}，拿各模型 productId
3. POST /teleai-api/console/productResource/queryBalance，{"prodIds":[...]}，
   返回每个产品的 balanceList，isFree=true 的就是免费额度
   （balanceInit 总量 / balanceValue 剩余 / unitName 单位）
"""
import json
import ssl
import urllib.error
import urllib.request

from .main import RULE, ApiError, as_float, pad
from .messages import get as t

SLUG = "teleai"
SITE = "https://console.teleai.com.cn"
API = "https://console.teleai.com.cn/teleai-api"
URL_CASH = API + "/consoleDashboard/getBalance"
URL_MARKET = API + "/maas-model-center/models/market/page"
URL_BALANCE = API + "/console/productResource/queryBalance"
FIELDS = [
    {"key": "cookie", "label_key": "teleai.field.cookie", "secret": True},
]

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/131.0.0.0 Safari/537.36")


def _post(cookie, url, body):
    """cookie 会话的 POST（空 JSON body 也是 JSON），失败统一转 ApiError。"""
    if "=" not in cookie:
        raise ApiError(json.dumps({"Code": "BadCookie",
                                   "Message": "cookie 要整条粘贴（形如 token=...; 名字=值），"
                                             "不能只有值"},
                                  ensure_ascii=False), 0)
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Cookie": cookie, "User-Agent": _UA,
                                          "Accept": "application/json",
                                          "Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25,
                                    context=ssl.create_default_context()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            code = str(json.loads(detail).get("code") or ("HTTP%d" % e.code))
        except ValueError:
            code = "HTTP%d" % e.code
        raise ApiError(json.dumps({"Code": code, "Message": detail[:200]},
                                  ensure_ascii=False), e.code) from None
    except urllib.error.URLError as e:
        raise ApiError(json.dumps({"Code": "NetworkError",
                                   "Message": "连不上 %s：%s" % (url, e.reason)},
                                  ensure_ascii=False), 0) from None
    try:
        d = json.loads(raw)
    except ValueError:
        raise ApiError(json.dumps({"Code": "Unparseable",
                                   "Message": str(raw)[:200]},
                                  ensure_ascii=False), 0) from None
    if not isinstance(d, dict) or str(d.get("code")) not in ("0", "200"):
        raise ApiError(json.dumps({"Code": str(d.get("code") or "HTTP500"),
                                   "Message": d.get("msg") or str(d)[:200]},
                                  ensure_ascii=False), 0)
    return d.get("data")


def fetch(values):
    cookie = values["cookie"]

    # 现金余额（data 直接是数字）
    cash = _post(cookie, URL_CASH, {})
    cash = cash if isinstance(cash, (int, float)) else None

    # 模型市场 → productId 列表
    market = _post(cookie, URL_MARKET, {})
    items = market.get("list") if isinstance(market, dict) else None
    if not isinstance(items, list):
        items = []
    ids, names = [], {}
    for m in items:
        prod = (m.get("postpaid") or {}).get("productId")
        if prod:
            ids.append(str(prod))
            names[str(prod)] = m.get("modelCode") or str(prod)

    # 逐产品余额（免费额度 + 资源包）
    free, packs = [], []
    if ids:
        data = _post(cookie, URL_BALANCE, {"prodIds": ids})
        if isinstance(data, list):
            for item in data:
                code = names.get(str(item.get("prodId")), str(item.get("prodId")))
                for b in item.get("balanceList") or []:
                    row = {"模型": code, "总量": b.get("balanceInit"),
                           "剩余": b.get("balanceValue"), "单位": b.get("unitName") or ""}
                    if b.get("isFree"):
                        free.append(row)
                    else:
                        packs.append(row)

    return {"现金余额": cash, "免费额度": free, "资源包": packs}


def summary(rep):
    free = rep.get("免费额度") or []
    if free:
        return t("teleai.summary_free", count=len(free))
    return t("teleai.summary_none")


def _l(key):
    return t("teleai.label." + key)


def _num(v):
    """79.3542 保持原样，100.0 显示成 100。"""
    f = as_float(v)
    if f is None:
        return str(v)
    return str(int(f)) if f == int(f) else str(f)


def _fmt(row):
    return "%s   %s / %s %s" % (row["模型"], _num(row["剩余"]),
                                _num(row["总量"]), row["单位"])


def render(rep):
    lines = []
    cash = rep.get("现金余额")
    if cash is not None:
        lines.append("  " + pad(_l("cash")) + _num(cash))

    free = rep.get("免费额度") or []
    for row in free:
        lines.append("  " + _fmt(row) + " " + _l("free"))
    packs = rep.get("资源包") or []
    for row in packs:
        lines.append("  " + _fmt(row) + " " + _l("pack"))
    if not free and not packs:
        lines.append("  " + _l("no_quota"))

    lines.append(RULE)
    lines.append("  " + pad(_l("status")) + (_l("usable") if free else _l("not_usable")))
    return lines
