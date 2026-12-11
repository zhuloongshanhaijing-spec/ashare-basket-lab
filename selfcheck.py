#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核对 demo 的已知数字。不一致就非零退出。

    python3 selfcheck.py

做三件事：
1. 重跑一遍全链路（合成数据，非真实行情；不联网、不下单），抓取它打印的 KNOWN 行；
2. 逐项核对 EXPECTED；
3. 核对归因账本的行数，以及输出里确实写了「合成数据，非真实行情」。

EXPECTED 是**一次已验证运行**的记录（见 RELEASE-CANDIDATE-REPORT.md）。
任何一项不符都说明代码或数据变了 —— 这时不要改 EXPECTED，先查为什么。
"""
import contextlib
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

EXPECTED = {
    "pool_size": 8,
    "rebalance_fills": 8,
    "auction_bids": 4,
    "auction_fills": 1,
    "attribution_lines": 33,
    "final_equity": 999760.75,
}
NOTICE = "合成数据，非真实行情"

FAILED = []


def _check(name, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + name + ((" ｜ " + str(detail)) if detail else ""))
    if not cond:
        FAILED.append(name)


def main():
    import demo

    tmp = tempfile.mkdtemp(prefix="selfcheck-")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        demo.run(out_dir=tmp)
    text = buf.getvalue()

    print("== selfcheck：核对 demo 的已知数字 ==")
    known = None
    for line in text.splitlines():
        if line.startswith("KNOWN "):
            known = {}
            for kv in line[len("KNOWN "):].split():
                k, _, v = kv.partition("=")
                known[k] = v
    _check("demo 打印了 KNOWN 行", known is not None)
    if known is None:
        print("demo 输出：\n" + text)
        return 1

    for key, exp in EXPECTED.items():
        got = known.get(key)
        ok = got is not None and abs(float(got) - float(exp)) < 1e-6
        _check("%s = %s" % (key, exp), ok, "实际 %s" % got)

    att = os.path.join(tmp, "attribution.jsonl")
    n = 0
    if os.path.exists(att):
        with open(att, encoding="utf-8") as f:
            n = sum(1 for line in f if line.strip())
    _check("归因账本行数 = %d" % EXPECTED["attribution_lines"],
           n == EXPECTED["attribution_lines"], "实际 %d" % n)
    _check("输出里写明了「%s」" % NOTICE, NOTICE in text)

    print("")
    if FAILED:
        print("❌ %d 项不符：%s" % (len(FAILED), "；".join(FAILED)))
        return 1
    print("✅ 全部一致（合成数据，非真实行情）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
