#!/usr/bin/env python3
"""终端文案：读 CredCheck-config/messages.yaml，缺项回落到内置默认值。

yaml 不存在时按内置默认值自动生成一份；删掉它就恢复出厂文案。
值里的 {xxx} 是占位符，由代码填。
"""
import os
import sys

from . import yamlconf

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(SCRIPT_DIR, "CredCheck-config")
MESSAGES_FILE = os.path.join(CONFIG_DIR, "messages.yaml")

HEADER = """# credcheck 界面文案｜改完直接生效，不用重装，删掉本文件就恢复内置默认
# 语法：两空格缩进、key: value、key: | 块文本、# 注释必须独占一行
# 值里的 {xxx} 是占位符，别删；留空或类型不对会回落到内置默认

"""

DEFAULTS = {
    "cli": {
        "description": "终端查看各平台账号余额：{names}",
        "provider": "平台名；省略就拉取所有已经配好凭据的平台",
        "json": "输出 JSON",
        "reset": "忘掉已保存的凭据，重新输入",
        "import": "从指定 yaml 文件导入凭据，合并进 accounts.yaml",
        "export": "把 accounts.yaml 导出到指定文件夹（文件名不变）",
        "none_configured": "还没有任何平台的凭据，单独跑一个平台按提示录入，例如：{prog} deepseek",
    },
    "account_io": {
        "import_ok": "已导入 {count} 个平台：{platforms}",
        "import_missing": "文件不存在：{path}",
        "import_empty": "文件里没有可识别的凭据节点",
        "import_skip": "跳过 {platform}：{reason}",
        "skip_unknown": "不是已支持的平台",
        "skip_fields": "缺必填字段 {fields}",
        "skip_shape": "节点不是 key: value 结构",
        "export_ok": "已导出到 {path}（权限 600）",
        "export_exists": "{path} 已存在，先删掉或换一个文件夹",
        "export_empty": "现在还没有任何凭据可导出",
        "export_fail": "写不进 {path}：{error}",
    },
    "common": {
        "canceled": "已取消。",
        "cleared": "已清除 {path} 里的凭据",
        "saved": "已保存到 {path}（权限 600）",
        "failed": "查询失败：{error}",
        "no_creds": "缺少凭据",
        "note_now": "给这个账户加个备注（可留空，回车跳过）：",
    },
    "wizard": {
        "intro": "{title} 需要一对凭据",
        "reuse": "已保存 {masked}，回车即可沿用",
        "empty": "{label} 不能为空",
        "keep": "（回车沿用 {masked}）",
        "checking": "正在验证…",
        "failed": "验证失败：{error}",
        "hint": "提示：{hint}",
        "retry": "再试一次（{attempt}/{limit}）。",
        "refill": "再填一次（{attempt}/{limit}）。",
        "give_up": "三次都没通过，先确认凭据和权限再运行。",
        "passed": "验证通过：{summary}",
        "incomplete": "字段没填全，先看上面说明再来。",
        "note": "给这个账户加个备注（可留空，如「学生号」）：",
        "save": "保存到 {path} 以便下次免输？[Y/n] ",
    },
    "qwen": {
        "title": "千问 / 阿里云账号",
        "help": "这里要的是阿里云 AccessKey（不是百炼的 sk- API Key）\n"
                "申请地址：https://ram.console.aliyun.com/manage/ak\n"
                "查询走 BSS OpenAPI，需要 bss:* 只读权限（资源 *），推荐用 RAM 用户的 AccessKey",
        "summary": "可用金额 {amount}",
        "field": {
            "ak": "AccessKey ID",
            "sk": "AccessKey Secret（输入时不显示）",
            "sts": "STS Token",
        },
        "hints": {
            "InvalidAccessKeyId.NotFound": "AccessKey ID 不存在：确认是不是这个账号的 AK。",
            "InvalidAccessKeyId": "AccessKey ID 无效。",
            "SignatureDoesNotMatch": "签名不匹配：Secret 抄错，或 AK/SK 不属于同一对。",
            "Forbidden.RAM": "RAM 用户缺权限：需要对应的 bss:* 只读权限（资源 *）。",
            "NoPermission": "RAM 用户缺权限：需要对应的 bss:* 只读权限（资源 *）。",
            "SecurityTokenExpired": "STS 临时凭据已过期，重新获取。",
            "InvalidSecurityToken.Expired": "STS 临时凭据已过期，重新获取。",
        },
        "label": {
            "balance": "余额",
            "available": "可用",
            "cash": "现金",
            "credit": "信控",
            "bill": "账单",
            "coupon": "卡券",
            "package": "资源包",
            "this_month": "本月",
            "that_month": "该月",
            "nothing_charged": "{period}没有产生费用",
            "bill_line": "{month} 消费 {spent} · 券抵 {deduct} · 实付 {paid}",
            "product_line": "{name:<14} {bar} {amount}",
            "coupon_summary": "卡券 {count} 张 · 可用合计 {amount}",
            "coupon_none": "卡券 0 张 · 没有卡券",
            "coupon_item": "· {name} [{status}]",
            "coupon_line": "{type} {remain} / {amount} · {expiry}",
            "package_summary": "资源包 {count} 个",
            "package_none": "资源包  无",
            "package_line": "· {name} 剩 {remaining}/{total} {unit} · {expiry}",
        },
    },
    "deepseek": {
        "title": "DeepSeek",
        "help": "这里要的是 DeepSeek 开放平台的 API Key（sk- 开头，不是千问那个 AccessKey）\n"
                "申请地址：https://platform.deepseek.com/api_keys\n"
                "余额接口：GET https://api.deepseek.com/user/balance",
        "summary": "余额 {total}（赠金 {granted} / 充值 {topped}）",
        "field": {
            "api_key": "API Key（输入时不显示）",
        },
        "hints": {
            "authentication_error": "API Key 无效或已删除：到 platform.deepseek.com 重新建一个。",
            "401": "API Key 无效或已删除：到 platform.deepseek.com 重新建一个。",
            "insufficient_balance": "余额不足，接口被拒。",
            "402": "余额不足，接口被拒。",
            "invalid_parameters": "请求参数不对，可能是 Key 里混进了空格或换行。",
            "rate_limit": "请求太频繁，稍等一会儿再试。",
            "429": "请求太频繁，稍等一会儿再试。",
            "server_error": "DeepSeek 服务端出错，过会儿再试。",
        },
        "label": {
            "balance": "余额",
            "granted": "赠金",
            "topped": "充值",
            "status": "状态",
            "usable": "有余额，可正常调用",
            "not_usable": "余额为 0，调用会被拒",
            "no_info": "接口没返回 balance_infos（账号可能还没开通）",
        },
    },
}

_cache = None


def _merge(base, extra):
    """以默认值为骨架合入用户改过的项：只认同类型的字符串，其余一律用默认。"""
    patch = extra if isinstance(extra, dict) else {}
    out = {}
    for key, value in base.items():
        if isinstance(value, dict):
            out[key] = _merge(value, patch.get(key))
        else:
            custom = patch.get(key)
            out[key] = custom if isinstance(custom, str) and custom.strip() else value
    return out


def _load():
    global _cache
    if _cache is not None:
        return _cache
    if not os.path.exists(MESSAGES_FILE):
        yamlconf.write(MESSAGES_FILE, DEFAULTS, header=HEADER)
    data = yamlconf.read(MESSAGES_FILE)
    if os.path.exists(MESSAGES_FILE) and not data:
        print("messages.yaml 读不出内容，先用内置文案", file=sys.stderr)
    _cache = _merge(DEFAULTS, data)
    return _cache


def reload():
    global _cache
    _cache = None
    return _load()


def get(key, **kwargs):
    """按 "scope.name" 取一段文案，kwargs 填占位符；取不到就原样返回 key。"""
    node = _load()
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return key
        node = node[part]
    if not isinstance(node, str):
        return key
    if not kwargs:
        return node
    try:
        return node.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return node


def block(key):
    """取一整个子映射（比如 hints 表）。取不到返回空 dict。"""
    node = _load()
    for part in key.split("."):
        if not isinstance(node, dict):
            return {}
        node = node.get(part)
    return node if isinstance(node, dict) else {}
