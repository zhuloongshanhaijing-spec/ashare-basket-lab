#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""维护者侧：把 inbox 里的载荷汇总成池内统计（contrib/pool_baseline.json）。

    python3 contrib/pool_stats.py --write

只做聚合：不输出任何单个贡献者的成绩，不排名。同一假名的窗口重叠会被跳过，
避免重复计数。载荷来自公开 issue，是不可信输入：先校验再汇总。
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from contrib.auto.contract import POOL_SCHEMA, STATUSES, validate_payload  # noqa: E402
from contrib.export_trades import LOT_BUCKETS  # noqa: E402

NL = chr(10)
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_INBOX = os.path.join(HERE, "inbox")
DEFAULT_OUT = os.path.join(HERE, "pool_baseline.json")


def load_inbox(inbox):
    """读 inbox 里的全部 .json。返回 (通过校验的载荷, 没通过的个数)。"""
    good = []
    bad = 0
    try:
        names = sorted(name for name in os.listdir(inbox) if name.endswith(".json"))
    except OSError:
        return good, bad
    for name in names:
        try:
            with open(os.path.join(inbox, name), encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError):
            bad += 1
            continue
        if validate_payload(payload):
            bad += 1
            continue
        good.append(payload)
    return good, bad


def dedupe(payloads):
    """按批次号去重；同一假名的窗口重叠也跳过。返回 (保留, 重复, 重叠)。"""
    seen = set()
    spans = {}
    kept = []
    duplicates = 0
    overlaps = 0
    ordered = sorted(payloads, key=lambda p: (p["pseudonym"], p["window"]["since"],
                                              p["batch_id"]))
    for payload in ordered:
        batch = payload["batch_id"]
        if batch in seen:
            duplicates += 1
            continue
        seen.add(batch)
        since = payload["window"]["since"]
        until = payload["window"]["until"]
        mine = spans.setdefault(payload["pseudonym"], [])
        if any(not (until < other_since or since > other_until)
               for other_since, other_until in mine):
            overlaps += 1
            continue
        mine.append((since, until))
        kept.append(payload)
    return kept, duplicates, overlaps


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def summarize(payloads, skipped):
    """只算聚合量。个人层面的数字只以「中位数」和「最大占比」的形式出现。"""
    by_status = {name: 0 for name in STATUSES}
    buckets = {name: {"lots_bucket": name, "orders": 0, "filled_orders": 0,
                      "ordered_shares": 0, "filled_shares": 0, "notional": 0.0}
               for name, _lo, _hi in LOT_BUCKETS}
    totals = {"orders": 0, "filled_orders": 0, "ordered_shares": 0, "filled_shares": 0,
              "notional": 0.0, "fee": 0.0}
    per_person = {}
    slip_medians = []
    slip_n = 0
    first = None
    last = None
    for payload in payloads:
        orders = payload["orders"]
        totals["orders"] += orders["total"]
        totals["filled_orders"] += orders["filled_orders"]
        totals["ordered_shares"] += orders["ordered_shares"]
        totals["filled_shares"] += orders["filled_shares"]
        totals["notional"] += orders["filled_notional"]
        totals["fee"] += orders["fee_total"]
        for name, value in orders["by_status"].items():
            by_status[name] += value
        for row in orders["by_lots_bucket"]:
            target = buckets[row["lots_bucket"]]
            for key in ("orders", "filled_orders", "ordered_shares", "filled_shares"):
                target[key] += row[key]
            target["notional"] += row["notional"]
        person = per_person.setdefault(payload["pseudonym"], {"orders": 0, "filled": 0})
        person["orders"] += orders["total"]
        person["filled"] += orders["filled_orders"]
        if orders["slippage_bps"]:
            slip_medians.append(orders["slippage_bps"]["median"])
            slip_n += orders["slippage_bps"]["n"]
        since = payload["window"]["since"]
        until = payload["window"]["until"]
        first = since if first is None or since < first else first
        last = until if last is None or until > last else last
    for row in buckets.values():
        row["notional"] = round(row["notional"], 2)
    rates = [person["filled"] / person["orders"] for person in per_person.values()
             if person["orders"] > 0]
    biggest = max((person["orders"] for person in per_person.values()), default=0)
    return {
        "schema": POOL_SCHEMA,
        "generated_at": datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "contributors": len(per_person),
        "batches": len(payloads),
        "orders_total": totals["orders"],
        "filled_orders": totals["filled_orders"],
        "ordered_shares": totals["ordered_shares"],
        "filled_shares": totals["filled_shares"],
        "filled_notional": round(totals["notional"], 2),
        "fee_total": round(totals["fee"], 2),
        "fill_rate": (round(totals["filled_orders"] / totals["orders"], 4)
                      if totals["orders"] else None),
        "share_fill_rate": (round(totals["filled_shares"] / totals["ordered_shares"], 4)
                            if totals["ordered_shares"] else None),
        "fill_rate_median": (round(_median(rates), 4) if rates else None),
        "by_status": by_status,
        "by_lots_bucket": [buckets[name] for name, _lo, _hi in LOT_BUCKETS],
        "slippage_bps_median_of_medians": (round(_median(slip_medians), 2)
                                           if slip_medians else None),
        "slippage_n": slip_n,
        "top_contributor_share": (round(biggest / totals["orders"], 4)
                                  if totals["orders"] else None),
        "window": {"first": first, "last": last},
        "skipped": skipped,
    }


def render_markdown(base):
    def pct(value):
        return "—" if value is None else "%.1f%%" % (value * 100.0)

    def num(value):
        return "—" if value is None else "%.2f" % value

    window = base["window"]
    span = "—" if not window["first"] else "%s ~ %s" % (window["first"], window["last"])

    lines = ["# 池内统计（%s）" % base["generated_at"], "",
             "- 贡献者 %d 位，批次 %d 份，委托 %d 条（窗口 %s）"
             % (base["contributors"], base["batches"], base["orders_total"], span),
             "- 成交率：合计 %s；按股 %s；各贡献者中位数 %s"
             "（最大一位占 %s 的委托量）" % (pct(base["fill_rate"]), pct(base["share_fill_rate"]),
                                          pct(base["fill_rate_median"]),
                                          pct(base["top_contributor_share"])),
             "- 相对参考价的偏离：各贡献者中位数的中位数 %s bps（n=%d）"
             % (num(base["slippage_bps_median_of_medians"]), base["slippage_n"]),
             "- 跳过：无效 %d，重复 %d，窗口重叠 %d"
             % (base["skipped"]["invalid"], base["skipped"]["duplicate"],
                base["skipped"]["overlap"]),
             "", "## 按委托手数分桶", "",
             "| 手数 | 委托笔数 | 成交笔数 | 成交率 | 委托股数 | 成交股数 |",
             "|---|---|---|---|---|---|"]
    for row in base["by_lots_bucket"]:
        rate = (row["filled_orders"] / row["orders"]) if row["orders"] else None
        lines.append("| %s | %d | %d | %s | %d | %d |"
                     % (row["lots_bucket"], row["orders"], row["filled_orders"],
                        pct(rate), row["ordered_shares"], row["filled_shares"]))
    lines += ["", "数据来自自愿提交、未经核实的记录；只做聚合，不排名。"]
    return NL.join(lines) + NL


def main(argv=None):
    parser = argparse.ArgumentParser(description="把 inbox 汇总成池内统计")
    parser.add_argument("--inbox", default=DEFAULT_INBOX)
    parser.add_argument("--write", action="store_true", help="写回 contrib/pool_baseline.json")
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    payloads, invalid = load_inbox(args.inbox)
    kept, duplicates, overlaps = dedupe(payloads)
    base = summarize(kept, {"invalid": invalid, "duplicate": duplicates, "overlap": overlaps})
    print(render_markdown(base))
    if args.write:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(base, ensure_ascii=False, indent=2, sort_keys=True) + NL)
        print("已写：%s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
