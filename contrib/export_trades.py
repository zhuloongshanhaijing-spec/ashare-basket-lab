#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把你自己导出的成交记录转成可提交的文件：逐笔 JSONL，或只有统计数字的摘要。

    # 逐笔（会公开日期 / 代码 / 方向 / 价格 / 手数 / 费用）
    python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl
    python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl --equity my_equity.csv

    # 聚合：只写 summary.json（笔数 / 金额 / 费用 / 日期范围 / 标的数量）
    python3 contrib/export_trades.py --input my_export.csv --aggregate

只用标准库；不联网；只读你用 --input / --equity 指定的文件；除输出文件外不写别的地方。

逐笔输出的字段**只有这六个**：date / code / side / price / lots / fee
（--equity 给出一条净值曲线时，另写一个 equity.jsonl，字段 date / equity。
  equity 是**归一化净值**（按文件顺序第一行 = 1.0），不是绝对金额 —— 绝对净值
  等于公开你的账户余额，我们不收。）

聚合输出 summary.json 的键只有：schema / trades / buy_trades / sell_trades /
by_lots / total_amount / total_fee / avg_amount_per_trade / date_range /
symbol_count / lot_size。**没有任何 code、price 或逐笔 date**；date_range 只有
最早与最晚两个日期。金额 = price x lots x lot_size（--lot-size，默认 100）。
聚合模式不接受 --output / --equity / --equity-output（它们属于逐笔输出）。

**绝不读取或输出**：凭据、cookie、账号、持仓明细、身份信息。实现上：
- 输入或输出文件名里带 auth / cookie / key / token / secret / password /
  credential / session 一律拒绝执行（退出码 2），输入文件不会被打开；
- 表头或 JSON 键里出现敏感列（account / cookie / token / password / name /
  phone / email / id_card / balance / holdings / position / market_value /
  order_id / seat / counterparty 及其中文写法）时，这些列被**丢弃**，
  输出只保留白名单六列，并打印提示；
- 不把输入文件的内容打印到屏幕，只打印条数。

提交前请自己打开输出文件看一遍（见 contrib/README.md）。
"""
import argparse
import csv
import datetime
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
             "holdings", "position", "market_value", "order_id", "order_no", "seat",
             "counterparty", "持仓", "账号", "账户", "姓名", "手机", "邮箱", "身份证",
             "仓位", "市值", "余额", "委托号", "席位", "对手方")
BAD_FILENAME = ("auth", "cookie", "key", "token", "secret", "password",
                "credential", "session")

SUMMARY_NAME = "summary.json"
# (桶名, 最小手数, 最大手数)；按手数升序，最后一桶没有上限
LOT_BUCKETS = (("1", 1, 1), ("2-5", 2, 5), ("6-10", 6, 10), ("11-20", 11, 20),
               ("21-50", 21, 50), ("51-100", 51, 100), ("101+", 101, None))
DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%m/%d/%Y",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
                "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y%m%d%H%M%S")
INF = float("inf")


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


def dropped_columns(rows, header):
    """表头（CSV）或键（JSONL）里命中敏感词的列。返回值只用来数个数，不打印列名。"""
    if header:
        cols = list(header)
    else:
        cols = []
        for r in rows:
            if isinstance(r, dict):
                for k in r:
                    if k not in cols:
                        cols.append(k)
    return [c for c in cols
            if c is not None and any(s in str(c).strip().lower() for s in SENSITIVE)]


def clean_rows(rows):
    """白名单六列 + 校验。返回 (可用记录, 跳过的行数)。"""
    out = []
    skipped = 0
    for r in rows:
        if not isinstance(r, dict):
            skipped += 1
            continue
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
            lots = int(lots_f)
        except Exception:
            skipped += 1
            continue
        # 价格必须是正的有限数、手数是正整数、费用是有限数；
        # NaN / inf / 0 / 负数会污染聚合金额，直接跳过。
        if not (0 < price < INF and abs(fee) < INF and lots_f == lots and lots >= 1):
            skipped += 1
            continue
        out.append({"date": rec["date"], "code": rec["code"], "side": side,
                    "price": price, "lots": lots, "fee": fee})
    return out, skipped


def parse_date(text, cache):
    """日期字符串 -> datetime（去掉时区）；解析不了返回 None。结果按字符串缓存。"""
    if text not in cache:
        value = None
        try:
            value = datetime.datetime.fromisoformat(text).replace(tzinfo=None)
        except ValueError:
            for fmt in DATE_FORMATS:
                try:
                    value = datetime.datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
        cache[text] = value
    return cache[text]


def date_range(records):
    """最早与最晚的成交日期（原样保留）。日期写法解析不了时退回按字符串比较。"""
    dates = [r["date"] for r in records]
    if not dates:
        return {"first": None, "last": None}
    cache = {}
    parsed = [parse_date(d, cache) for d in dates]
    if all(p is not None for p in parsed):
        pairs = list(zip(parsed, dates))
        return {"first": min(pairs)[1], "last": max(pairs)[1]}
    return {"first": min(dates), "last": max(dates)}


def lot_bucket(lots):
    label = LOT_BUCKETS[0][0]
    for name, lo, _hi in LOT_BUCKETS:
        if lots >= lo:
            label = name
    return label


def build_summary(records, lot_size):
    """只算统计数字：没有任何 code、price 或逐笔 date。"""
    buckets = {name: {"lots_bucket": name, "trades": 0, "amount": 0.0}
               for name, _lo, _hi in LOT_BUCKETS}
    buy = sell = 0
    total_amount = 0.0
    total_fee = 0.0
    for r in records:
        amount = r["price"] * r["lots"] * lot_size
        b = buckets[lot_bucket(r["lots"])]
        b["trades"] += 1
        b["amount"] += amount
        total_amount += amount
        total_fee += r["fee"]
        if r["side"] == "buy":
            buy += 1
        else:
            sell += 1
    n = len(records)
    for b in buckets.values():
        b["amount"] = round(b["amount"], 2)
    return {
        "schema": "contrib.summary.v1",
        "trades": n,
        "buy_trades": buy,
        "sell_trades": sell,
        "by_lots": [buckets[name] for name, _lo, _hi in LOT_BUCKETS],
        "total_amount": round(total_amount, 2),
        "total_fee": round(total_fee, 2),
        "avg_amount_per_trade": round(total_amount / n, 2) if n else 0.0,
        "date_range": date_range(records),
        "symbol_count": len({r["code"] for r in records}),
        "lot_size": lot_size,
    }


def main():
    ap = argparse.ArgumentParser(description="把成交导出转成可提交的逐笔 JSONL 或聚合摘要")
    ap.add_argument("--input", required=True, help="你的成交导出（CSV 或 JSONL）")
    ap.add_argument("--output", default=None,
                    help="逐笔输出路径，例如 trades.jsonl（默认模式必填）")
    ap.add_argument("--equity", default=None, help="可选：净值曲线（CSV 或 JSONL）")
    ap.add_argument("--equity-output", default=None,
                    help="可选：净值输出路径（默认 equity.jsonl）")
    ap.add_argument("--aggregate", action="store_true",
                    help="只写 summary.json（统计数字，没有逐笔明细）")
    ap.add_argument("--lot-size", type=int, default=100,
                    help="聚合模式算金额用：1 手 = 多少股（默认 100）")
    args = ap.parse_args()

    if args.aggregate:
        for flag, value in (("--output", args.output), ("--equity", args.equity),
                            ("--equity-output", args.equity_output)):
            if value:
                sys.stderr.write("拒绝执行：--aggregate 只写 %s，不接受 %s（它属于逐笔输出）"
                                 % (SUMMARY_NAME, flag) + NL)
                return 2
        if args.lot_size < 1:
            sys.stderr.write("拒绝执行：--lot-size 必须是正整数" + NL)
            return 2
    elif not args.output:
        sys.stderr.write("缺少 --output（逐笔模式要写 trades.jsonl）；只要摘要请加 --aggregate" + NL)
        return 2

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
    for p in (args.output, args.equity_output):
        # 防止把凭据文件（auth.json / token.txt 之类）当成输出覆盖掉
        if p and check_path(p):
            sys.stderr.write("拒绝执行：输出文件名含敏感词，不写它（避免覆盖你的凭据文件）" + NL)
            return 2

    try:
        rows, header = read_rows(args.input)
    except (OSError, UnicodeDecodeError, csv.Error, ValueError):
        sys.stderr.write("读不了这个文件：请确认它是 UTF-8 编码的 CSV 或 JSONL" + NL)
        return 1
    dropped = dropped_columns(rows, header)
    out, skipped = clean_rows(rows)

    if args.aggregate:
        summary = build_summary(out, args.lot_size)
        with open(SUMMARY_NAME, "w", encoding="utf-8") as f:
            f.write(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + NL)
        print("读入 %d 行，计入 %d 行，跳过 %d 行" % (len(rows), len(out), skipped))
        if dropped:
            print("已丢弃敏感列 %d 个（只按白名单六列统计）" % len(dropped))
        print("输出文件：%s（聚合摘要，没有逐笔明细）" % SUMMARY_NAME)
    else:
        with open(args.output, "w", encoding="utf-8") as f:
            for rec in out:
                f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + NL)
        print("读入 %d 行，写出 %d 行，跳过 %d 行" % (len(rows), len(out), skipped))
        if dropped:
            print("已丢弃敏感列 %d 个（输出只保留白名单六列）" % len(dropped))
        print("输出文件：" + os.path.basename(args.output))
    if not out:
        print("提示：没有任何一行可用，请确认表头里有 日期 / 代码 / 方向 / 价格 / 手数 / 费用")
    print("提交前请自己打开输出文件看一遍。")

    if args.equity:
        try:
            eq_rows, _ = read_rows(args.equity)
        except (OSError, UnicodeDecodeError, csv.Error, ValueError):
            sys.stderr.write("读不了净值文件：请确认它是 UTF-8 编码的 CSV 或 JSONL" + NL)
            return 1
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
                value = float(str(e).strip())
            except Exception:
                continue
            if not abs(value) < INF:
                continue
            eq_out.append({"date": str(d).strip(), "equity": value})
        base = eq_out[0]["equity"] if eq_out else 0.0
        if not eq_out:
            print("净值曲线没有可用行，没有写 equity.jsonl")
        elif not base > 0:
            print("净值曲线第一行不是正数，无法归一化，没有写 equity.jsonl")
        else:
            path = args.equity_output or os.path.join(os.path.dirname(os.path.abspath(args.output)),
                                                     "equity.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                for rec in eq_out:
                    rec["equity"] = round(rec["equity"] / base, 6)
                    f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + NL)
            print("净值曲线 %d 行 -> %s（已归一化，第一行 = 1.0）"
                  % (len(eq_out), os.path.basename(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
