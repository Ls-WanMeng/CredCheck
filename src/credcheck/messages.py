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
        "description": "终端查看各平台 AI 账号余额",
        "provider": "省略就查上次查过的平台，all 查所有已导入的",
        "json": "输出 JSON",
        "reset": "忘掉已保存的凭据，重新输入",
        "all": "查所有已经配好凭据的平台",
        "help_flag": "显示本帮助并退出",
        "head_positional": "参数",
        "head_options": "选项",
        "platforms_heading": "平台列表",
        "all_title": "所有已导入的平台",
        "bad_platform": "没有这个平台：{input}（跑 credcheck --help 看全部平台，或 credcheck start 挑）",
        "start_heading": "快捷入口",
        "start_help": "credcheck start\ncredcheck update",
        "config_heading": "配置选项",
        "config_help": "credcheck config --import 导入文件 --export 导出文件夹 --edit",
        "config_dir_heading": "配置文件",
        "config_dir_line": "配置目录 {path}",
        "none_configured": "还没有任何平台的凭据，单独跑一个平台按提示录入，例如：{prog} deepseek",
    },
    "start": {
        "intro": "选择要查的平台（支持多选）：",
        "hint": "空格 选中/取消   ↑↓ 移动   数字 直接选   回车 开始查   q 退出",
        "imported": "已导入",
        "not_imported": "未导入",
        "none_selected": "一个都没选，这次不查了。",
        "prompt": "输入要查的序号（空格分隔，直接回车取消）：",
        "bad_input": "序号不对：{input}",
    },
    "update": {
        "checking": "正在查 {repo} 的最新 Release…",
        "current": "本地 {current}，Release 上是 {latest}",
        "latest": "已经是最新版本（{version}），不用动。",
        "need": "开始更新到 {latest}…",
        "script": "用仓库根目录的 install.sh 装：{target}",
        "script_fallback": "拿不到 install.sh（或本机没有 sh），直接装包…",
        "done": "更新完成：{version}。开着的终端重开一下，新版本才生效。",
        "fail": "更新失败（退出码 {code}）：{error}",
        "no_release": "{repo} 还没有发 Release",
        "no_wheel": "Release {tag} 里没有 .whl 或 .tar.gz 安装包（{repo}）",
        "net_fail": "查不到 Release 信息：{error}",
        "no_installer": "这个环境里没有 pip，也找不到 uv，手动装：{cmd}",
        "unconfigured": "还没填仓库地址：把 update.py 顶上的 REPO 换成 owner/repo（也可以直接粘 GitHub 链接）",
    },
    "config": {
        "description": "管理 accounts.yaml：导入、导出，或者直接改",
        "usage_hint": "用法：credcheck config --import 导入文件 --export 导出文件夹 --edit",
        "moved": "导入、导出挪到 config 子命令了：",
        "import": "从指定 yaml 文件导入凭据，合并进 accounts.yaml",
        "export": "把 accounts.yaml 导出到指定文件夹（文件名不变）",
        "edit": "用当前终端的默认编辑器打开 accounts.yaml（认 VISUAL/EDITOR，没设就用 nano/vim）",
        "edit_opened": "用 {editor} 打开 {path}",
        "edit_no_editor": "找不到终端编辑器：装个 nano 或 vim，或者先设好 EDITOR 再跑",
        "edit_done": "改完保存了就在这儿回车，我核对一遍：",
        "edit_fail": "打不开 {path}：{error}",
        "empty": "{path} 里还没有任何凭据，跑 credcheck 某个平台按提示录入就行",
        "status_title": "现在的配置（{path}）：",
        "status_empty": "（没有字段）",
        "status_missing": "  缺 {fields}",
        "status_note": "  备注：{note}",
        "status_unknown": "不是已支持的平台（或节点不是 key: value），会被忽略",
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
    "kimi": {
        "title": "Kimi（Moonshot）",
        "help": "这里要的是 Kimi 开放平台的 API Key（sk- 开头，Bearer 认证）\n"
                "申请地址：https://platform.moonshot.cn/console/api-keys\n"
                "国内站 api.moonshot.cn 与国际站 platform.kimi.ai 的 Key 不通用，混用会 401",
        "summary": "可用余额 {amount}",
        "field": {
            "api_key": "API Key（输入时不显示）",
        },
        "hints": {
            "401": "Key 无效，或者国内站/国际站的 Key 用错了。",
            "exceeded_current_quota_error": "可用余额不够了，充值或用券后再调。",
        },
        "label": {
            "balance": "余额",
            "voucher": "代金券",
            "cash": "现金",
            "status": "状态",
            "usable": "可用余额 > 0，能调用",
            "not_usable": "可用余额 <= 0，调用会被拒",
        },
    },
    "siliconflow": {
        "title": "硅基流动 SiliconFlow",
        "help": "聚合平台，余额 = 充值余额 + 赠送余额\n"
                "申请地址：https://cloud.siliconflow.cn/account/ak\n"
                "国内站 api.siliconflow.cn，国际站 api.siliconflow.com，Key 各自独立",
        "summary": "总余额 {total}（充值 {charge} / 赠送 {gift}）",
        "field": {
            "api_key": "API Key（输入时不显示）",
        },
        "hints": {
            "401": "Key 无效，或站点（.cn / .com）用错了。",
            "20015": "账号状态异常，去官网看看是否被限制。",
        },
        "label": {
            "balance": "余额",
            "charge": "充值",
            "gift": "赠送",
            "status": "状态",
            "usable": "有余额，可正常调用",
            "not_usable": "余额为 0，调用会被拒",
        },
    },
    "stepfun": {
        "title": "阶跃星辰 StepFun",
        "help": "查询当前账户可用余额、累计充值和累计赠送\n"
                "申请地址：https://platform.stepfun.com/interface-key\n"
                "余额接口：GET https://api.stepfun.com/v1/accounts",
        "summary": "可用余额 {balance}",
        "field": {
            "api_key": "API Key（输入时不显示）",
        },
        "hints": {
            "401": "Key 无效或已作废。",
        },
        "label": {
            "balance": "余额",
            "type": "类型",
            "prepaid": "预付费",
            "postpaid": "后付费",
            "cash": "累计充值",
            "voucher": "累计赠送",
            "status": "状态",
            "usable": "有余额，可正常调用",
            "not_usable": "余额为 0，调用会被拒",
        },
    },
    "minimax": {
        "title": "MiniMax",
        "help": "按量和套餐是两套接口，用的 Key 也不一样，填了哪个就查哪个（都可不填）\n"
                "按量余额：GET https://api.minimaxi.com/v1/account/balance（Admin API Key）\n"
                "套餐余量：GET https://www.minimaxi.com/v1/token_plan/remains（订阅 Key）\n"
                "申请地址：https://platform.minimaxi.com/user-center/basic-information",
        "summary_pay": "按量余额 {amount}",
        "summary_plan": "套餐余量已返回 {count} 项",
        "summary_fail": "两个接口都没通",
        "plan_count": "余量 {count} 项",
        "no_api_key": "没填按量 Key，跳过按量余额",
        "no_plan_key": "没填订阅 Key，跳过套餐余量",
        "field": {
            "api_key": "按量 Admin API Key（可留空）",
            "plan_key": "订阅 Key（Token Plan，可留空）",
        },
        "hints": {
            "invalid_api_key": "这个接口要 Admin API Key（团队管理员的 Key），普通按量 Key 会被拒。",
            "1004": "鉴权失败：Key 不对，或者订阅 Key / 按量 Key 混用了。",
            "401": "鉴权失败：Key 不对，或者订阅 Key / 按量 Key 混用了。",
        },
        "label": {
            "pay": "按量",
            "plan": "套餐",
        },
    },
    "openrouter": {
        "title": "OpenRouter",
        "help": "要 Management API Key（不是普通的 sk-or-... 调用 Key）\n"
                "申请地址：https://openrouter.ai/settings/keys\n"
                "余额 = total_credits - total_usage，美元计价",
        "summary": "余额 {balance}（已购 {credits} / 已用 {usage}）",
        "field": {
            "api_key": "Management API Key（输入时不显示）",
        },
        "hints": {
            "401": "Key 无效，或者不是 Management Key。",
            "403": "这个 Key 拿不到 credits，换成 Management Key 再试。",
        },
        "label": {
            "balance": "余额",
            "credits": "已购",
            "usage": "已用",
            "status": "状态",
            "usable": "还有额度，能调用",
            "not_usable": "额度用完了，调用会被拒",
        },
    },
    "novita": {
        "title": "Novita AI",
        "help": "接口返回值单位是万分之一美元，这里已经换算成美元显示\n"
                "申请地址：https://novita.ai/settings/key-management\n"
                "余额接口：GET https://api.novita.ai/openapi/v1/billing/balance/detail",
        "summary": "余额 {amount}",
        "field": {
            "api_key": "API Key（输入时不显示）",
        },
        "hints": {
            "401": "Key 无效或已删除。",
        },
        "label": {
            "balance": "余额",
            "cash": "现金",
            "credit": "授信",
            "pending": "待扣",
            "invoice": "欠费",
            "status": "状态",
            "usable": "有额度，能调用",
            "not_usable": "额度为 0，调用会被拒",
        },
    },
    "teleai": {
        "title": "中国电信 · 天翼AI开放平台",
        "help": "这里要的是浏览器登录后的整条 cookie，不是 API Key\n"
                "怎么拿：浏览器打开 https://console.teleai.com.cn 登录，"
                "F12 → Application → Cookies，把 cookie 整条复制过来"
                "（形如 token=...; 名字=值）\n"
                "查现金余额与各模型免费额度（isFree 的 balanceList）",
        "summary_free": "{count} 个模型有免费额度",
        "summary_none": "没有查到免费额度",
        "field": {
            "cookie": "控制台整条 cookie（输入时不显示）",
        },
        "hints": {
            "BadCookie": "cookie 要整条粘贴（形如 token=...; 名字=值），不能只有值。",
            "4001": "cookie 失效或没登录：重新登录 console.teleai.com.cn，把新的整条 cookie 粘过来。",
            "401": "cookie 失效或没登录：重新登录 console.teleai.com.cn，把新的整条 cookie 粘过来。",
            "HTTP401": "cookie 失效或没登录：重新登录 console.teleai.com.cn，把新的整条 cookie 粘过来。",
            "NetworkError": "连不上电信的服务器，检查网络（该域名需国内网络可达）。",
        },
        "label": {
            "cash": "现金余额",
            "free": "（免费额度）",
            "pack": "（资源包）",
            "no_quota": "接口没返回额度数据",
            "status": "状态",
            "usable": "有免费额度，可发起任务",
            "not_usable": "没有免费额度，调用会被拒",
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
