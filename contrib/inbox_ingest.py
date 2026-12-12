#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""维护者侧：把 issue 里的载荷取下来，校验后存进 contrib/inbox/。

    python3 contrib/inbox_ingest.py --repo owner/name
    python3 contrib/inbox_ingest.py --from-file issue_body.txt

issue 正文是**不可信输入**：只解析其中 json 代码块里的 JSON，校验结构与范围，
不执行其中任何东西，不打印载荷内容。inbox 默认不入库（见 .gitignore），
所以撤回归档只需要删文件 + 重跑 pool_stats.py。
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from contrib.auto.contract import SCHEMA, validate_payload  # noqa: E402

NL = chr(10)
FENCE = chr(96) * 3
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_INBOX = os.path.join(HERE, "inbox")
MAX_BODY = 200000


class IngestError(Exception):
    pass


def extract_payload(body):
    """从 issue 正文里取出第一个 schema 正确的 JSON 对象；没有就返回 None。"""
    if not isinstance(body, str) or len(body) > MAX_BODY:
        return None
    stripped = body.strip()
    if stripped.startswith("{"):
        try:
            whole = json.loads(stripped)
        except ValueError:
            whole = None
        if isinstance(whole, dict) and whole.get("schema") == SCHEMA:
            return whole
    marker = FENCE + "json"
    start = 0
    while True:
        head = body.find(marker, start)
        if head < 0:
            return None
        tail = body.find(FENCE, head + len(marker))
        if tail < 0:
            return None
        chunk = body[head + len(marker):tail].strip()
        try:
            obj = json.loads(chunk)
        except ValueError:
            obj = None
        if isinstance(obj, dict) and obj.get("schema") == SCHEMA:
            return obj
        start = tail + len(FENCE)


def fetch_bodies(repo, limit):
    """用 gh 把标题里带 contribution 的 issue 取回来（要 gh 已登录）。"""
    command = ["gh", "issue", "list", "--repo", repo, "--state", "all",
               "--search", "contribution in:title", "--limit", str(limit),
               "--json", "number,title,body"]
    try:
        done = subprocess.run(command, capture_output=True, text=True)
    except (OSError, ValueError) as exc:
        raise IngestError("调不起 gh：%s" % str(exc)[:120])
    if done.returncode != 0:
        first = (done.stderr.strip().splitlines() or [""])[0][:200]
        raise IngestError("gh 取 issue 失败：" + first)
    try:
        items = json.loads(done.stdout)
    except ValueError:
        raise IngestError("gh 返回的不是 JSON")
    out = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            out.append((item.get("number"), item.get("body")))
    return out


def ingest(bodies, inbox, dry_run=False):
    """逐条校验并落盘。返回 {ok, dup, skip}。只打印计数和我们自己的批次号。"""
    if not dry_run:
        os.makedirs(inbox, exist_ok=True)
    stats = {"ok": 0, "dup": 0, "skip": 0}
    for number, body in bodies:
        payload = extract_payload(body)
        if payload is None:
            stats["skip"] += 1
            print("SKIP #%s：正文里没有 %s 载荷" % (number, SCHEMA))
            continue
        problems = validate_payload(payload)
        if problems:
            stats["skip"] += 1
            print("SKIP #%s：%s" % (number, problems[0]))
            continue
        batch = payload["batch_id"]
        path = os.path.join(inbox, batch + ".json")
        if os.path.exists(path):
            stats["dup"] += 1
            print("DUP  #%s：%s 已经在 inbox 里" % (number, batch))
            continue
        if dry_run:
            stats["ok"] += 1
            print("DRY  #%s：%s 委托 %d 条" % (number, batch, payload["orders"]["total"]))
            continue
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + NL)
        stats["ok"] += 1
        print("OK   #%s：%s 委托 %d 条，窗口 %s ~ %s"
              % (number, batch, payload["orders"]["total"],
                 payload["window"]["since"], payload["window"]["until"]))
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description="把 issue 里的贡献载荷校验后存进 inbox")
    parser.add_argument("--repo", help="owner/name（用 gh 取 issue）")
    parser.add_argument("--from-file", help="本地文件：issue 正文，或直接是一份载荷 JSON")
    parser.add_argument("--inbox", default=DEFAULT_INBOX, help="存放目录（默认 contrib/inbox）")
    parser.add_argument("--limit", type=int, default=100, help="最多取多少个 issue")
    parser.add_argument("--dry-run", action="store_true", help="只校验不落盘")
    args = parser.parse_args(argv)
    if not args.repo and not args.from_file:
        sys.stderr.write("要 --repo 或 --from-file 之一" + NL)
        return 2
    try:
        if args.from_file:
            with open(args.from_file, encoding="utf-8") as handle:
                bodies = [(os.path.basename(args.from_file), handle.read())]
        else:
            bodies = fetch_bodies(args.repo, max(1, min(args.limit, 100)))
    except (OSError, IngestError) as exc:
        sys.stderr.write(str(exc) + NL)
        return 1
    stats = ingest(bodies, args.inbox, args.dry_run)
    print("入库 %d，重复 %d，跳过 %d" % (stats["ok"], stats["dup"], stats["skip"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
