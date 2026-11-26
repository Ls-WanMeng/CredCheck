#!/usr/bin/env python3
"""极简 yaml 读写：只覆盖本项目用到的子集，不引第三方依赖。

支持：两空格缩进的分层、`key: value`、`key: |` 块文本、独占一行的 # 注释、
最外层成对的引号。列表、锚点、多文档之类的一概不支持，也不需要。
"""
import os


def _scalar(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _quote(value):
    text = str(value)
    if not text or text[0] in "\"'#|> " or ": " in text or text.endswith(":"):
        return '"%s"' % text.replace('"', "”")
    return text


def parse(source):
    """把 yaml 文本转成嵌套 dict；看不懂的行直接跳过。"""
    root = {}
    stack = [(-1, root)]
    lines = source.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        key, sep, value = stripped.partition(":")
        if not sep:
            continue
        key = _scalar(key)
        value = value.strip()

        while len(stack) > 1 and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]

        if value.startswith("|") or value.startswith(">"):
            block = []
            base = None
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip():
                    nindent = len(nxt) - len(nxt.lstrip(" "))
                    if nindent <= indent:
                        break
                    if base is None:
                        base = nindent
                    block.append(nxt[base:] if nindent >= base else nxt.strip())
                else:
                    block.append("")
                i += 1
            while block and not block[-1]:
                block.pop()
            parent[key] = ("\n".join(block) if value.startswith("|")
                           else " ".join(x for x in block if x))
        elif value == "":
            node = {}
            parent[key] = node
            stack.append((indent, node))
        else:
            parent[key] = _scalar(value)
    return root


def dump(node, indent=0):
    pad = "  " * indent
    lines = []
    for key, value in node.items():
        if isinstance(value, dict):
            lines.append("%s%s:" % (pad, key))
            lines.append(dump(value, indent + 1))
        elif isinstance(value, str) and "\n" in value:
            lines.append("%s%s: |" % (pad, key))
            for line in value.splitlines():
                lines.append("%s  %s" % (pad, line) if line else "")
        elif isinstance(value, bool):
            lines.append("%s%s: %s" % (pad, key, "true" if value else "false"))
        else:
            lines.append("%s%s: %s" % (pad, key, _quote(value)))
    return "\n".join(lines) if lines else "{}"


def read(path):
    """读 yaml；不存在或读不动就返回空 dict（再加 utf-8-sig 兼容 BOM）。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = parse(f.read())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, data, mode=None, header=""):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if header:
            f.write(header)
        f.write(dump(data))
        f.write("\n")
    if mode is not None:
        os.chmod(path, mode)
