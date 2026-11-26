#!/usr/bin/env python3
import argparse
import getpass
import hashlib
import hmac
import json
import os
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HOST = "business.aliyuncs.com"
URL = "https://" + HOST + "/"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CRED_FILE = os.path.join(SCRIPT_DIR, "CredCheck-config", "qwen_access_key.json")
ALGO = "ACS3-HMAC-SHA256"


# ---------- 签名 ----------

def _pe(value):
    """ACS3 的 percent-encode：和 quote(safe='~') 一致，空格编码为 %20。"""
    return urllib.parse.quote(str(value), safe="~")


def _sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


class ApiError(Exception):
    HINTS = {
        "InvalidAccessKeyId.NotFound": "AccessKey ID 不存在：确认是不是这个账号的 AK。",
        "InvalidAccessKeyId": "AccessKey ID 无效。",
        "SignatureDoesNotMatch": "签名不匹配：Secret 抄错，或 AK/SK 不属于同一对。",
        "Forbidden.RAM": "RAM 用户缺权限：需要对应的 bss:* 只读权限（资源 *）。",
        "NoPermission": "RAM 用户缺权限：需要对应的 bss:* 只读权限（资源 *）。",
        "SecurityTokenExpired": "STS 临时凭据已过期，重新获取。",
        "InvalidSecurityToken.Expired": "STS 临时凭据已过期，重新获取。",
    }

    def __init__(self, raw, status):
        self.status = status
        self.raw = raw
        try:
            d = json.loads(raw)
        except ValueError:
            d = {}
        self.code = d.get("Code") or d.get("code") or "HTTP%d" % status
        self.message = d.get("Message") or d.get("message") or raw[:200]
        self.request_id = d.get("RequestId") or d.get("requestId") or ""
        super().__init__("%s: %s" % (self.code, self.message))

    def hint(self):
        for key, text in self.HINTS.items():
            if self.code.startswith(key):
                return text
        return ""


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
    headers["User-Agent"] = "qwen-balance/1.3 (python-urllib)"

    req = urllib.request.Request(URL, data=body_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout,
                                    context=ssl.create_default_context()) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        raise ApiError(raw, e.code) from None
    except urllib.error.URLError as e:
        raise SystemExit("网络不通：%s" % e.reason)
    return json.loads(raw)


# ---------- 凭据 ----------

def load_credentials():
    """按 环境变量 > 配置文件 取凭据；返回 dict（没有返回 None）。"""
    ak = os.environ.get("ALIBABA_CLOUD_ACCESS_KEY_ID")
    sk = os.environ.get("ALIBABA_CLOUD_ACCESS_KEY_SECRET")
    sts = os.environ.get("ALIBABA_CLOUD_SECURITY_TOKEN")
    if not (ak and sk) and os.path.exists(CRED_FILE):
        try:
            with open(CRED_FILE) as f:
                conf = json.load(f)
        except (OSError, ValueError):
            conf = {}
        ak = ak or conf.get("access_key_id")
        sk = sk or conf.get("access_key_secret")
        sts = sts or conf.get("sts_token")
        if not (ak and sk):
            return None
        # 老版本存的凭据没有 note 字段：这次提醒补一个
        return {"ak": ak, "sk": sk, "sts": sts, "note": conf.get("note") or "",
                "missing_note": "note" not in conf}
    return ({"ak": ak, "sk": sk, "sts": sts, "note": "", "missing_note": False}
            if (ak and sk) else None)


def mask(token):
    return "****" if len(token) < 9 else "%s****%s" % (token[:4], token[-4:])


MISSING_HELP = """缺少凭据。去这里建 AccessKey（RAM 控制台 → 访问凭据）：
  https://ram.console.aliyun.com/manage/ak
拿到后直接运行 python3 qwen_balance.py，按提示输入即可。"""


def save_credentials(ak, sk, sts, note=None):
    os.makedirs(os.path.dirname(CRED_FILE), exist_ok=True)
    conf = {"access_key_id": ak, "access_key_secret": sk}
    if sts:
        conf["sts_token"] = sts
    if note is not None:
        conf["note"] = note
    fd = os.open(CRED_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(conf, f, indent=2)
        f.write("\n")
    os.chmod(CRED_FILE, 0o600)
    print("已保存到 %s（权限 600）" % CRED_FILE)


def setup_wizard(existing=None):
    """首次运行引导：输入 AK/SK，验证通过后再保存。返回 (creds, 余额行)。"""
    print("\n首次使用需要一对阿里云 AccessKey（不是百炼的 sk- API Key）")
    print("  申请地址：https://ram.console.aliyun.com/manage/ak")
    print("  查询走 BSS OpenAPI（business.aliyuncs.com），需 bss:* 只读权限\n（推荐“使用 RAM 用户 AccessKey”安全性较高）")
    if existing:
        print("  已保存 %s，直接回车即可沿用\n" % mask(existing[0]))

    for attempt in range(1, 4):
        try:
            ak = input("AccessKey ID：").strip()
            if not ak and existing:
                ak, sk, sts = existing
                print("  沿用已保存的 %s" % mask(ak))
            else:
                if not ak:
                    print("  AccessKey ID 不能为空，重来。\n")
                    continue
                print("AccessKey Secret：（输入时不显示）")
                sk = getpass.getpass("  Secret：").strip()
                sts = ""
                if not sk:
                    print("  Secret 不能为空，重来。\n")
                    continue
        except EOFError:
            raise SystemExit("\n已取消。" + MISSING_HELP)

        print("  正在验证…")
        try:
            row = query_balance(ak, sk, sts or None)
        except ApiError as e:
            print("  验证失败：%s" % e, file=sys.stderr)
            hint = e.hint()
            if hint:
                print("  提示：%s" % hint, file=sys.stderr)
            if attempt < 3:
                print("  再试一次（%d/3）。\n" % attempt)
                continue
            raise SystemExit("\n三次都没通过，先确认 AccessKey 和权限再运行。")
        print("  验证通过：可用金额 %s\n" % money(row.get("可用金额"), row.get("币种") or ""))
        try:
            note = input("给这个账户加个备注（可留空，如「学生号」）：").strip()
        except EOFError:
            note = ""
        try:
            ans = input("保存到 %s 以便下次免输？[Y/n] " % CRED_FILE).strip().lower()
        except EOFError:
            ans = "n"
        if ans in ("", "y", "yes", "是", "1"):
            save_credentials(ak, sk, sts, note)
        return {"ak": ak, "sk": sk, "sts": sts, "note": note,
                "missing_note": False}, row
    raise SystemExit(MISSING_HELP)


def ask_note_if_missing(creds):
    """老版本存的凭据没有备注时，问一次并记住（空备注也算记住）。"""
    if not creds.get("missing_note") or not sys.stdin.isatty():
        return creds
    try:
        note = input("\n给这个账户加个备注（可留空，回车跳过）：").strip()
    except EOFError:
        return creds
    save_credentials(creds["ak"], creds["sk"], creds["sts"], note)
    creds["note"], creds["missing_note"] = note, False
    return creds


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
    rows, page = [], 1
    try:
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
    products, total, coupon, currency = [], 0.0, 0.0, ""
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


def build_report(ak, sk, sts):
    """把所有能拿到的信息装进一个 dict；单项失败只影响该项。"""
    rep = {}
    for key, fn in (("余额", lambda: query_balance(ak, sk, sts)),
                    ("账单", lambda: fetch_bill(ak, sk, sts)),
                    ("卡券", lambda: fetch_coupons(ak, sk, sts)),
                    ("资源包", lambda: fetch_packages(ak, sk, sts))):
        try:
            rep[key] = fn()
        except ApiError as e:
            rep[key] = {"错误": "%s: %s" % (e.code, e.message)}
    return rep


# ---------- 数值工具 ----------

def as_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def money(v, currency=""):
    f = as_float(v)
    if f is None:
        return "-"
    s = "{:,.2f}".format(f)
    return ("%s %s" % (currency, s)) if currency else s


def coupon_total(rows):
    total, cur = 0.0, ""
    for c in rows:
        if c.get("状态") == "可用":
            total += as_float(c.get("剩余")) or 0.0
            cur = cur or c.get("币种") or ""
    return total, cur


def bar(fraction, width=10):
    fraction = max(0.0, min(1.0, fraction))
    n = int(round(fraction * width))
    return "█" * n + "░" * (width - n)


# ---------- 终端渲染 ----------

RULE = "  " + "─" * 36


def render_terminal(rep, note=""):
    bal = rep.get("余额") or {}
    lines = ["", "  千问 / 阿里云账号" + (" · %s" % note if note else "")]
    lines.append("  " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    lines.append(RULE)

    if "错误" in bal:
        lines.append("  余额    查询失败：%s" % bal["错误"])
    else:
        cur = bal.get("币种") or ""
        cash = as_float(bal.get("现金余额")) or 0.0
        credit = as_float(bal.get("信控额度")) or 0.0
        lines.append("  余额")
        lines.append("   可用   %s" % money(bal.get("可用金额"), cur))
        if credit > 0:
            lines.append("   现金   %s   信控 %s" % (money(cash, cur), money(credit, cur)))
        else:
            lines.append("   现金   %s" % money(cash, cur))

    lines.append(RULE)
    bill = rep.get("账单") or {}
    if "错误" in bill:
        lines.append("  账单    查询失败：%s" % bill["错误"])
    else:
        cur = bill.get("币种") or ""
        lines.append("  %s 消费 %s · 券抵 %s · 实付 %s" % (
            bill["月份"], money(bill["消费"], cur),
            money(bill["券抵扣"], cur), money(bill["实付"], cur)))
        prods = [p for p in bill["产品"] if p["金额"] > 0]
        if not prods:
            lines.append("   %s没有产生费用" % (
                "本月" if bill["月份"] == datetime.now().strftime("%Y-%m") else "该月"))
        elif len(prods) == 1:
            lines.append("   %s %s" % (prods[0]["名称"], money(prods[0]["金额"], cur)))
        else:
            top = max(p["金额"] for p in prods)
            for p in prods[:6]:
                lines.append("   %-14s %s %s" % (
                    p["名称"][:14], bar(p["金额"] / top), money(p["金额"], cur)))

    lines.append(RULE)
    coupons = rep.get("卡券")
    if isinstance(coupons, dict):
        lines.append("  卡券    查询失败：%s" % coupons["错误"])
    else:
        avail, ccur = coupon_total(coupons)
        if not coupons:
            lines.append("  卡券 0 张 · 没有卡券")
        else:
            lines.append("  卡券 %d 张 · 可用合计 %s" % (len(coupons), money(avail, ccur)))
        for c in coupons:
            lines.append("   · %s [%s]" % (c["名称"], c["状态"]))
            lines.append("     %s %s / %s · %s" % (
                c["类型"], money(c["剩余"], c["币种"]),
                money(c["面额"], c["币种"]), c["到期"] or "-"))

    lines.append(RULE)
    pkgs = rep.get("资源包")
    if isinstance(pkgs, dict):
        lines.append("  资源包  查询失败：%s" % pkgs["错误"])
    elif not pkgs:
        lines.append("  资源包  无")
    else:
        lines.append("  资源包 %d 个" % len(pkgs))
        for p in pkgs[:8]:
            lines.append("   · %s 剩 %s/%s %s · %s" % (
                p["名称"], p["剩余"], p["总量"], p["单位"], p["到期"] or "-"))
    lines.append("")
    print("\n".join(lines))


# ---------- 入口 ----------

def main():
    p = argparse.ArgumentParser(
        prog="qwen_balance.py",
        description="查看千问/阿里云账号：余额、本月消费、卡券、资源包")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--reset", action="store_true", help="忘掉已保存的 AccessKey，重新输入")
    args = p.parse_args()

    if args.reset:
        if os.path.exists(CRED_FILE):
            os.remove(CRED_FILE)
            print("已清除 %s" % CRED_FILE)
        else:
            print("没有保存过凭据，直接输入即可")

    creds = load_credentials()
    rep = None
    if creds is None:
        if sys.stdin.isatty():
            creds, row = setup_wizard()
            rep = {"余额": row}
        else:
            raise SystemExit(MISSING_HELP)

    if rep is None:
        creds = ask_note_if_missing(creds)
        rep = build_report(creds["ak"], creds["sk"], creds["sts"])

    if args.json:
        payload = dict(rep)
        if creds.get("note"):
            payload = {"备注": creds["note"], **rep}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        render_terminal(rep, creds.get("note") or "")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(130)