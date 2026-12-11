#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把你自己导出的成交记录转成匿名 JSONL。

    python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl
    python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl --equity my_equity.csv

只用标准库；不联网；只读你用 --input / --equity 指定的文件；不写别的地方。

输出字段**只有这六个**：date / code / side / price / lots / fee
（--equity 给出一条净值曲线时，另写一个 equity.jsonl，字段 date / equity）

**绝不读取或输出**：凭据、cookie、账号、持仓明细、身份信息。实现上：
- 输入文件名里带 auth / cookie / key / token / secret / password / credential / session
  一律拒绝执行（退出码 2），不打开文件；
- 表头或 JSON 键里出现敏感列（account / cookie / token / password / name / phone /
  email / id_card / balance / holdings / position 及其中文写法）时，这些列被**丢弃**，
  输出只保留白名单六列，并打印提示；
- 不把输入文件的内容打印到屏幕，只打印条数。

提交前请自己打开输出文件看一遍（见 contrib/README.md）。
"""
import argparse
import csv
import json
import os
import sys

NL = chr(10)
OUT_FIELDS = ("date", "code", "side", "price", "lots", "fee")
ALIASES = {
    "date": ("date", "日期", "成交日期", "time", "datetime"),
    "code": ("code", "代码", "symbol", "ticker"),
    "side": ("side", "方向", "买卖", "action", "type"),
    "price": ("price", "价格", "成交价", "成交价格"),
    "lots": ("lots", "手数", "数量", "qty", "quantity", "volume"),
    "fee": ("fee", "费用", "手续费", "commission"),
}
SENSITIVE = ("account", "cookie", "token", "password", "passwd", "secret", "api_key",
             "apikey", "name", "phone", "email", "id_card", "identity", "balance",
             "holdings", "position", "持仓", "账号", "账户", "姓名", "手机", "邮箱",
             "身份证")
BAD_FILENAME = ("auth", "cookie", "key", "token", "secret", "password",
                "credential", "session")


def check_path(path):
    base = os.path.basename(path).lower()
    for bad in BAD_FILENAME:
        if bad in base:
            return "输入文件名含敏感词 %s，不打开它" % bad
    return None


def read_rows(path):
    with open(path, encoding="utf-8-sig") as f:
        head = f.read(4096)
    if head.lstrip().startswith("{"):
        rows = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows, None
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), reader.fieldnames


def pick(row, field):
    for alias in ALIASES[field]:
        for k in row:
            if k is not None and str(k).strip().lower() == alias:
                return row[k]
    return None


def norm_side(v):
    s = str(v).strip().lower()
    if s in ("buy", "b", "买入", "买", "open", "long"):
        return "buy"
    if s in ("sell", "s", "卖出", "卖", "close"):
        return "sell"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--equity", default=None)
    ap.add_argument("--equity-output", default=None)
    args = ap.parse_args()

    for p in (args.input, args.equity):
        if not p:
            continue
        why = check_path(p)
        if why:
            sys.stderr.write("拒绝执行：" + why + NL)
            return 2
        if not os.path.isfile(p):
            sys.stderr.write("找不到文件：" + os.path.basename(p) + NL)
            return 1

    rows, header = read_rows(args.input)
    dropped = []
    if header:
        for h in header:
            low = str(h).strip().lower()
            if any(s in low for s in SENSITIVE):
                dropped.append(str(h))

    out = []
    skipped = 0
    for r in rows:
        rec = {}
        ok = True
        for field in OUT_FIELDS:
            v = pick(r, field)
            if v is None or str(v).strip() == "":
                ok = False
                break
            rec[field] = str(v).strip()
        if not ok:
            skipped += 1
            continue
        side = norm_side(rec["side"])
        if side is None:
            skipped += 1
            continue
        try:
            price = float(rec["price"])
            lots_f = float(rec["lots"])
            fee = float(rec["fee"])
        except Exception:
            skipped += 1
            continue
        if lots_f != int(lots_f):
            skipped += 1
            continue
        out.append({"date": rec["date"], "code": rec["code"], "side": side,
                    "price": price, "lots": int(lots_f), "fee": fee})

    with open(args.output, "w", encoding="utf-8") as f:
        for rec in out:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + NL)

    print("读入 %d 行，写出 %d 行，跳过 %d 行" % (len(rows), len(out), skipped))
    if dropped:
        print("已丢弃敏感列 %d 个（输出只保留白名单六列）" % len(dropped))
    print("输出文件：" + os.path.basename(args.output))
    print("提交前请自己打开输出文件看一遍。")

    if args.equity:
        eq_rows, _ = read_rows(args.equity)
        eq_out = []
        for r in eq_rows:
            d = pick(r, "date")
            e = None
            for alias in ("equity", "净值", "nav", "total"):
                for k in r:
                    if k is not None and str(k).strip().lower() == alias:
                        e = r[k]
                        break
                if e is not None:
                    break
            if d is None or e is None:
                continue
            try:
                eq_out.append({"date": str(d).strip(), "equity": float(str(e).strip())})
            except Exception:
                continue
        path = args.equity_output or os.path.join(os.path.dirname(os.path.abspath(args.output)),
                                                 "equity.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for rec in eq_out:
                f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + NL)
        print("净值曲线 %d 行 -> %s" % (len(eq_out), os.path.basename(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
