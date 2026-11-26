#!/usr/bin/env python3
"""千问 / 阿里云账号额度查询：BSS OpenAPI（business.aliyuncs.com）。

只放阿里云这套特有的东西：ACS3-HMAC-SHA256 签名、RPC 调用、余额/账单/卡券/资源包取数。
命令行、凭据存取、格式化在 main.py。
"""
import hashlib
import hmac
import json
import secrets
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .main import RULE, ApiError, as_float, bar, money
from .messages import get as t

SLUG = "qwen"
SITE = "https://bailian.console.aliyun.com"
FIELDS = [
    {"key": "ak", "label_key": "qwen.field.ak"},
    {"key": "sk", "label_key": "qwen.field.sk", "secret": True},
    {"key": "sts", "label_key": "qwen.field.sts", "secret": True, "optional": True},
]

HOST = "business.aliyuncs.com"
URL = "https://" + HOST + "/"
ALGO = "ACS3-HMAC-SHA256"


# ---------- 签名 ----------

def _pe(value):
    """ACS3 的 percent-encode：和 quote(safe='~') 一致，空格编码为 %20。"""
    return urllib.parse.quote(str(value), safe="~")


def _sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def call(action, version, params, ak, sk, sts_token=None, timeout=20):
    """发一个 RPC 请求，返回解析后的 JSON；失败抛 ApiError。"""
    body = "&".join("%s=%s" % (_pe(k), _pe(params[k]))
                    for k in sorted(params)) if params else ""
    body_bytes = body.encode()
    payload_hash = _sha256_hex(body_bytes)

    headers = {
        "host": HOST,
        "x-acs-action": action,
        "x-acs-version": version,
        "x-acs-date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "x-acs-signature-nonce": secrets.token_hex(16),
        "x-acs-content-sha256": payload_hash,
        "accept": "application/json",
    }
    if body:
        headers["content-type"] = "application/x-www-form-urlencoded"
    if sts_token:
        headers["x-acs-security-token"] = sts_token

    signed_keys = sorted(k for k in headers
                         if k.startswith("x-acs-") or k in ("host", "content-type"))
    canonical_headers = "".join("%s:%s\n" % (k, headers[k].strip()) for k in signed_keys)
    canonical_request = "\n".join([
        "POST", "/", "", canonical_headers,
        ";".join(signed_keys), payload_hash,
    ])
    string_to_sign = ALGO + "\n" + _sha256_hex(canonical_request.encode())
    signature = hmac.new(sk.encode(), string_to_sign.encode(), hashlib.sha256).hexdigest()

    headers["Authorization"] = "%s Credential=%s,SignedHeaders=%s,Signature=%s" % (
        ALGO, ak, ";".join(signed_keys), signature)
    headers["User-Agent"] = "credcheck/0.2 (python-urllib)"

    req = urllib.request.Request(URL, data=body_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl.create_default_context()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        raise ApiError(raw, e.code) from None
    except urllib.error.URLError as e:
        raise ApiError(json.dumps({"Code": "NetworkError",
                                   "Message": "连不上 %s：%s" % (HOST, e.reason)},
                                  ensure_ascii=False), 0) from None
    return json.loads(raw)


# ---------- 取数 ----------

def query_balance(ak, sk, sts):
    """QueryAccountBalance：账号可用金额 / 现金 / 信控。"""
    d = call("QueryAccountBalance", "2017-12-14", {}, ak, sk, sts)
    if d.get("Success") is False:
        raise ApiError(json.dumps(d), 200)
    data = d.get("Data") or {}
    return {
        "币种": data.get("Currency"),
        "可用金额": data.get("AvailableAmount"),
        "现金余额": data.get("AvailableCashAmount"),
        "信控额度": data.get("CreditAmount"),
    }


COUPON_STATUS = {"AVAILABLE": "可用", "USED": "已用完", "EXPIRED": "已过期",
                 "FROZEN": "冻结", "REFUNDED": "已退款", "INVALID": "已失效"}


def _short_date(s):
    """'2027-11-26T16:00Z' -> '2027-11-26'。"""
    return str(s)[:10] if s else ""


def _num2(v):
    f = as_float(v)
    return "%.2f" % f if f is not None else (v or "")


def fetch_coupons(ak, sk, sts):
    """卡券列表。优先 DescribeCoupon，失败退回 QueryCashCoupons。"""
    rows = []
    try:
        page = 1
        while True:
            d = call("DescribeCoupon", "2023-09-30",
                     {"CurrentPage": page, "PageSize": 50}, ak, sk, sts)
            items = d.get("Data") or []
            for it in items:
                rows.append({
                    "名称": it.get("Remark") or it.get("CouponTypeName") or it.get("CouponNo"),
                    "类型": it.get("CouponTypeName") or it.get("CouponType"),
                    "面额": _num2(it.get("Amount")),
                    "剩余": _num2(it.get("RemainAmount")),
                    "币种": it.get("Currency"),
                    "状态": COUPON_STATUS.get(it.get("Status"), it.get("Status")),
                    "生效": _short_date(it.get("StartTime")),
                    "到期": _short_date(it.get("EndTime")),
                    "适用范围": "、".join(it.get("ItemNames") or []) or "",
                    "单号": str(it.get("CouponNo") or ""),
                })
            if not items or page * 50 >= (d.get("TotalCount") or 0):
                break
            page += 1
        return rows
    except ApiError:
        pass

    d = call("QueryCashCoupons", "2017-12-14", {"EffectiveOrNot": True}, ak, sk, sts)
    for it in (d.get("Data") or {}).get("CashCoupon") or []:
        rows.append({
            "名称": it.get("Description") or it.get("CashCouponNo"),
            "类型": "代金券",
            "面额": _num2(it.get("NominalValue")),
            "剩余": _num2(it.get("Balance")),
            "币种": "CNY",
            "状态": COUPON_STATUS.get(str(it.get("Status") or "").upper(), it.get("Status")),
            "生效": _short_date(it.get("EffectiveTime")),
            "到期": _short_date(it.get("ExpiryTime")),
            "适用范围": it.get("ApplicableProducts") or "",
            "单号": str(it.get("CashCouponNo") or ""),
        })
    return rows


def fetch_bill(ak, sk, sts, month=None):
    """QueryAccountBill：按月、按产品汇总。"""
    month = month or datetime.now().strftime("%Y-%m")
    d = call("QueryAccountBill", "2017-12-14",
             {"BillingCycle": month, "IsGroupByProduct": True,
              "PageNum": 1, "PageSize": 100}, ak, sk, sts)
    if d.get("Success") is False:
        raise ApiError(json.dumps(d), 200)
    dd = d.get("Data") or {}
    items = (dd.get("Items") or {}).get("Item") or []
    products = []
    total = coupon = 0.0
    currency = ""
    for it in items:
        amt = as_float(it.get("PretaxAmount")) or 0.0
        cp = ((as_float(it.get("DeductedByCoupons")) or 0.0)
              + (as_float(it.get("DeductedByCashCoupons")) or 0.0))
        total += amt
        coupon += cp
        currency = currency or it.get("Currency") or ""
        products.append({"名称": it.get("ProductName") or it.get("ProductCode") or "其他",
                         "金额": round(amt, 2), "券抵扣": round(cp, 2)})
    products.sort(key=lambda x: -x["金额"])
    return {"月份": dd.get("BillingCycle") or month, "消费": round(total, 2),
            "券抵扣": round(coupon, 2), "实付": round(max(total - coupon, 0), 2),
            "币种": currency or "CNY", "产品": products}


def fetch_packages(ak, sk, sts):
    """QueryResourcePackageInstances：资源包（token 包等）剩余。"""
    d = call("QueryResourcePackageInstances", "2017-12-14",
             {"PageNum": 1, "PageSize": 50}, ak, sk, sts)
    if d.get("Success") is False:
        raise ApiError(json.dumps(d), 200)
    dd = d.get("Data") or {}
    items = (dd.get("Instances") or {}).get("Instance") or []
    return [{
        "名称": it.get("Remark") or it.get("PackageType") or it.get("CommodityCode") or "资源包",
        "剩余": it.get("RemainingAmount") or "",
        "总量": it.get("TotalAmount") or "",
        "单位": it.get("RemainingAmountUnit") or it.get("TotalAmountUnit") or "",
        "状态": it.get("Status") or "",
        "到期": _short_date(it.get("ExpiryTime")),
    } for it in items]


def fetch(values):
    """余额是关键项，失败直接抛（向导靠它判凭据对不对）；其余项失败只记在报告里。"""
    ak, sk, sts = values["ak"], values["sk"], values.get("sts")
    rep = {"余额": query_balance(ak, sk, sts)}
    for key, fn in (("账单", fetch_bill), ("卡券", fetch_coupons), ("资源包", fetch_packages)):
        try:
            rep[key] = fn(ak, sk, sts)
        except ApiError as e:
            rep[key] = {"错误": "%s: %s" % (e.code, e.message)}
    return rep


def summary(rep):
    bal = rep.get("余额") or {}
    return t("qwen.summary", amount=money(bal.get("可用金额"), bal.get("币种") or ""))


# ---------- 渲染 ----------

def _l(key, **kwargs):
    return t("qwen.label." + key, **kwargs)


def coupon_total(rows):
    total, cur = 0.0, ""
    for c in rows:
        if c.get("状态") == "可用":
            total += as_float(c.get("剩余")) or 0.0
            cur = cur or c.get("币种") or ""
    return total, cur


def render(rep):
    lines = []

    bal = rep.get("余额") or {}
    cur = bal.get("币种") or ""
    cash = as_float(bal.get("现金余额")) or 0.0
    credit = as_float(bal.get("信控额度")) or 0.0
    lines.append("  " + _l("balance"))
    lines.append("   %s   %s" % (_l("available"), money(bal.get("可用金额"), cur)))
    if credit > 0:
        lines.append("   %s   %s   %s %s" % (
            _l("cash"), money(cash, cur), _l("credit"), money(credit, cur)))
    else:
        lines.append("   %s   %s" % (_l("cash"), money(cash, cur)))

    lines.append(RULE)
    bill = rep.get("账单") or {}
    if "错误" in bill:
        lines.append("  %s    %s" % (_l("bill"), t("common.failed", error=bill["错误"])))
    else:
        bcur = bill.get("币种") or ""
        lines.append("  " + _l("bill_line", month=bill["月份"],
                               spent=money(bill["消费"], bcur),
                               deduct=money(bill["券抵扣"], bcur),
                               paid=money(bill["实付"], bcur)))
        prods = [p for p in bill["产品"] if p["金额"] > 0]
        if not prods:
            period = (_l("this_month") if bill["月份"] == datetime.now().strftime("%Y-%m")
                      else _l("that_month"))
            lines.append("   " + _l("nothing_charged", period=period))
        elif len(prods) == 1:
            lines.append("   %s %s" % (prods[0]["名称"], money(prods[0]["金额"], bcur)))
        else:
            top = max(p["金额"] for p in prods)
            for p in prods[:6]:
                lines.append("   " + _l("product_line", name=p["名称"][:14],
                                        bar=bar(p["金额"] / top),
                                        amount=money(p["金额"], bcur)))

    lines.append(RULE)
    coupons = rep.get("卡券")
    if isinstance(coupons, dict):
        lines.append("  %s    %s" % (_l("coupon"), t("common.failed", error=coupons["错误"])))
    else:
        avail, ccur = coupon_total(coupons)
        if not coupons:
            lines.append("  " + _l("coupon_none"))
        else:
            lines.append("  " + _l("coupon_summary", count=len(coupons),
                                   amount=money(avail, ccur)))
        for c in coupons:
            lines.append("   " + _l("coupon_item", name=c["名称"], status=c["状态"]))
            lines.append("     " + _l("coupon_line", type=c["类型"],
                                      remain=money(c["剩余"], c["币种"]),
                                      amount=money(c["面额"], c["币种"]),
                                      expiry=c["到期"] or "-"))

    lines.append(RULE)
    pkgs = rep.get("资源包")
    if isinstance(pkgs, dict):
        lines.append("  %s    %s" % (_l("package"), t("common.failed", error=pkgs["错误"])))
    elif not pkgs:
        lines.append("  " + _l("package_none"))
    else:
        lines.append("  " + _l("package_summary", count=len(pkgs)))
        for p in pkgs[:8]:
            lines.append("   " + _l("package_line", name=p["名称"],
                                    remaining=p["剩余"], total=p["总量"],
                                    unit=p["单位"], expiry=p["到期"] or "-"))

    return lines
