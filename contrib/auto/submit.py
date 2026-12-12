# -*- coding: utf-8 -*-
"""提交：把载荷交出去的三条路。

* ``gh``   —— 调 GitHub CLI 开 issue（要你自己装好并登录 gh）。全自动，之后不用管。
* ``url``  —— 用浏览器打开一个预填好的 issue 页面（不用装任何东西），你点一下提交。
* ``file`` —— 只写文件，你自己拖进 issue 或 PR。

这一步是整个流程里**唯一**会联网、会起子进程的地方，而且只在 ``--submit`` 不是 none 时发生。
凭据由 gh 自己管：我们不读、不传、不打印任何 token；issue 正文走 ``--body-file``，
不放在命令行里（命令行会出现在进程列表里）。
"""
import subprocess
import webbrowser

NL = chr(10)
FENCE = chr(96) * 3
DEFAULT_REPO = "zhuloongshanhaijing-spec/ashare-basket-lab"
DEFAULT_LABEL = "contribution"
TITLE_PREFIX = "contribution"
MAX_URL_CHARS = 6000


def issue_title(batch_id):
    return TITLE_PREFIX + ": " + batch_id


def issue_body(payload_text, batch_id):
    return ("贡献批次 " + batch_id + NL + NL
            + "由 contrib/auto 生成。下面是完整载荷（JSON），"
            + "维护者用 contrib/inbox_ingest.py 读取。" + NL + NL
            + FENCE + "json" + NL + payload_text + NL + FENCE + NL)


def gh_ready():
    """gh 装好并且能跑吗（不联网）。"""
    try:
        done = subprocess.run(["gh", "--version"], capture_output=True, text=True)
    except (OSError, ValueError):
        return False
    return done.returncode == 0


def create_issue_gh(repo, title, body_path, label=DEFAULT_LABEL, dry_run=False):
    """返回 (成功?, 给人看的一句话)。失败时只回显 gh 的第一行错误。"""
    base = ["gh", "issue", "create", "--repo", repo, "--title", title, "--body-file", body_path]
    attempts = [base + ["--label", label], base] if label else [base]
    if dry_run:
        return True, "DRY-RUN（不联网、不起进程）：" + " ".join(attempts[0])
    last = ""
    for command in attempts:
        try:
            done = subprocess.run(command, capture_output=True, text=True)
        except (OSError, ValueError) as exc:
            return False, "调不起 gh：" + str(exc)[:120]
        if done.returncode == 0:
            lines = done.stdout.strip().splitlines()
            return True, "已开 issue：" + (lines[-1] if lines else "")[:200]
        lines = done.stderr.strip().splitlines()
        last = (lines[0] if lines else "")[:200]
    return False, "gh 开 issue 失败：" + last


def _quote(text):
    out = []
    for byte in text.encode("utf-8"):
        if ((48 <= byte <= 57) or (65 <= byte <= 90) or (97 <= byte <= 122)
                or byte in (45, 46, 95, 126)):
            out.append(chr(byte))
        else:
            out.append("%%%02X" % byte)
    return "".join(out)


def issue_url(repo, title, body):
    return ("https://github.com/" + repo + "/issues/new?title=" + _quote(title)
            + "&body=" + _quote(body))


def open_issue_url(repo, title, body):
    """返回 (成功?, 给人看的一句话)。预填链接超长会被服务端拒收，直接拒绝。"""
    url = issue_url(repo, title, body)
    if len(url) > MAX_URL_CHARS:
        return False, ("预填链接 %d 字符，超过上限 %d；"
                       "请改用 --submit gh 或 --submit file" % (len(url), MAX_URL_CHARS))
    try:
        webbrowser.open(url)
    except Exception as exc:
        return False, "打不开浏览器：" + str(exc)[:120]
    return True, "已在浏览器里打开预填的 issue 页面，点提交即可"
