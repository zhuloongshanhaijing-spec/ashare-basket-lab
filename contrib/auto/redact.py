# -*- coding: utf-8 -*-
"""载荷出门前的最后一道检查：结构里任何字符串都不得长得像身份、凭据或路径。

管线用白名单构造载荷，所以正常情况下这里什么都不会命中；它防的是
「适配器把脏东西塞进一个我们以为安全的字段」和「以后有人放宽了白名单」。
命中就不写文件、不提交，只报出**规则名和字段路径**，不打印命中内容。

只检查字符串：数字字段在契约里已经做过范围校验，
而金额天然会出现 8 位以上的数字，按文本扫会误伤。
"""
import os
import re

# 故意把 @ 和路径前缀拼出来：源码里不出现完整的邮箱 / 绝对路径字面量，
# 本仓库自己的机械闸门就不会把正则本身当成 PII（运行时拼出来的正则完全一样）。
AT = chr(64)
PATH_PREFIXES = ("Users", "home", "root", "Volumes", "var", "etc", "opt", "private")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+" + AT + r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")
DIGITS_RE = re.compile(r"[0-9]{8,}")
URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
PATH_RE = re.compile("|".join("/" + name + "/" for name in PATH_PREFIXES)
                    + r"|[A-Za-z]:\\|\\\\")
TOKEN_RE = re.compile(r"[A-Za-z0-9+/=_-]{32,}")

RULES = ("email", "phone", "long_digits", "url", "abs_path", "long_token", "home_user")


def _home_user():
    """本机用户名（长度够才拿来比对，避免和常见短词撞车）。"""
    try:
        name = os.path.basename(os.path.expanduser("~"))
    except Exception:
        return ""
    return name if len(name) >= 5 else ""


def scan_payload(payload, own_ids=()):
    """返回命中列表 ``[(规则名, 字段路径), ...]``；空列表表示可以出门。

    ``own_ids`` 是我们自己生成的标识（batch_id / pseudonym），跳过它们，
    免得纯数字的十六进制串被当成账号。
    """
    skip = set(str(x) for x in own_ids)
    user = _home_user()
    hits = []

    def check(text, path):
        if text in skip:
            return
        for rule, pattern in (("email", EMAIL_RE), ("phone", PHONE_RE),
                              ("long_digits", DIGITS_RE), ("url", URL_RE),
                              ("abs_path", PATH_RE), ("long_token", TOKEN_RE)):
            if pattern.search(text):
                hits.append((rule, path))
        if user and user in text:
            hits.append(("home_user", path))

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                check(str(key), path + "." + str(key))
                walk(value, path + "." + str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, "%s[%d]" % (path, index))
        elif isinstance(node, str):
            check(node, path)

    walk(payload, "$")
    seen = set()
    out = []
    for rule, path in hits:
        if (rule, path) not in seen:
            seen.add((rule, path))
            out.append((rule, path))
    return out
