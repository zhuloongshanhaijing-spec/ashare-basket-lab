# -*- coding: utf-8 -*-
"""把适配器产出的原始记录整理成一份可提交的载荷（contrib.auto.v1）。

这一步是纯计算：不联网、不写文件、不读环境变量。写文件与提交由 cli / submit 负责。

载荷里只有两类东西：跨账户汇总得上的统计数字（成交率、按委托手数分桶的成交情况、
相对参考价的偏离、归一化净值），以及你明确选择公开的逐笔委托。
绝对金额只出现在「成交金额 / 费用」这类汇总量里；净值一律归一化成窗口第一天 = 1.0。
"""
import hashlib
import json

from contrib.auto.contract import (ORDER_TYPES, SCHEMA, STATUSES, bump, clean_config,
                                   clean_equity, clean_order)
from contrib.export_trades import LOT_BUCKETS, lot_bucket

MAX_ORDERS = 100000
MAX_EQUITY = 20000
MAX_DAILY = 4000
DEFAULT_MAX_CHARS = 58000


class PipelineError(Exception):
    """管线拒绝继续（窗口太大、载荷超限等）。"""


def collect(adapter, since, until):
    """从适配器拿原始记录。适配器只要有 orders(since, until)；equity 可选。"""
    orders_fn = getattr(adapter, "orders", None)
    if not callable(orders_fn):
        raise PipelineError("适配器缺少 orders(since, until) 方法")
    raw_orders = []
    for record in orders_fn(since, until):
        raw_orders.append(record)
        if len(raw_orders) > MAX_ORDERS:
            raise PipelineError("窗口内委托超过 %d 条，请用 --since 缩小范围" % MAX_ORDERS)
    raw_equity = []
    equity_fn = getattr(adapter, "equity", None)
    if callable(equity_fn):
        for record in equity_fn(since, until):
            raw_equity.append(record)
            if len(raw_equity) > MAX_EQUITY:
                raise PipelineError("窗口内净值超过 %d 点，请用 --since 缩小范围" % MAX_EQUITY)
    return raw_orders, raw_equity


def normalize(raw_orders, raw_equity, qty_unit, lot_size):
    """白名单校验 + 单位统一。返回 (计入的委托, 计入的净值, 计数器)。"""
    cache = {}
    counters = {}
    kept = []
    for raw in raw_orders:
        record, why = clean_order(raw, qty_unit, lot_size, cache, counters)
        if record is None:
            bump(counters, why)
        else:
            kept.append(record)
    equity = []
    for raw in raw_equity:
        record, why = clean_equity(raw, cache)
        if record is None:
            bump(counters, why)
        else:
            equity.append(record)
    kept.sort(key=lambda r: (r["ts"], r["code"], r["side"], r["qty"]))
    return kept, equity, counters


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _p90(values):
    if not values:
        return None
    ordered = sorted(values)
    index = int(len(ordered) * 0.9)
    if index >= len(ordered):
        index = len(ordered) - 1
    return ordered[index]


def aggregate(kept, lot_size):
    """跨账户汇总得上的统计。返回 (orders 块, 按日期的成交聚合, 滑点样本)。"""
    by_status = {name: 0 for name in STATUSES}
    by_type = {name: 0 for name in ORDER_TYPES}
    reasons = {}
    buckets = {name: {"lots_bucket": name, "orders": 0, "filled_orders": 0,
                      "ordered_shares": 0, "filled_shares": 0, "notional": 0.0}
               for name, _lo, _hi in LOT_BUCKETS}
    daily = {}
    slippage = []
    filled_notional = 0.0
    fee_total = 0.0
    ordered_shares = 0
    filled_shares = 0
    filled_orders = 0
    without_avg = 0
    for record in kept:
        by_status[record["status"]] += 1
        if record.get("order_type"):
            by_type[record["order_type"]] += 1
        qty = record["qty"]
        filled = record["filled_qty"]
        ordered_shares += qty
        fee_total += record["fee"]
        lots = max(1, -(-qty // lot_size))
        row = buckets[lot_bucket(lots)]
        row["orders"] += 1
        row["ordered_shares"] += qty
        day = daily.setdefault(record["ts"][:10],
                               {"date": record["ts"][:10], "orders": 0, "filled": 0,
                                "notional": 0.0, "fee": 0.0})
        day["orders"] += 1
        day["fee"] += record["fee"]
        if filled > 0:
            filled_orders += 1
            filled_shares += filled
            row["filled_orders"] += 1
            row["filled_shares"] += filled
            price = record.get("avg_price")
            if price is None:
                without_avg += 1
                price = record["price"]
            notional = price * filled
            row["notional"] += notional
            filled_notional += notional
            day["filled"] += 1
            day["notional"] += notional
            if "avg_price" in record and "ref_price" in record:
                sign = 1.0 if record["side"] == "buy" else -1.0
                slippage.append((record["avg_price"] / record["ref_price"] - 1.0) * 10000.0 * sign)
        else:
            key = record.get("reason") or "unknown"
            reasons[key] = reasons.get(key, 0) + 1
    total = len(kept)
    for row in buckets.values():
        row["notional"] = round(row["notional"], 2)
    block = {
        "total": total,
        "filled_orders": filled_orders,
        "by_status": by_status,
        "by_type": by_type,
        "unfilled_reasons": dict(sorted(reasons.items())),
        "by_lots_bucket": [buckets[name] for name, _lo, _hi in LOT_BUCKETS],
        "ordered_shares": ordered_shares,
        "filled_shares": filled_shares,
        "filled_notional": round(filled_notional, 2),
        "fee_total": round(fee_total, 2),
        "fill_rate": round(filled_orders / total, 4) if total else 0.0,
        "share_fill_rate": round(filled_shares / ordered_shares, 4) if ordered_shares else 0.0,
        "slippage_bps": None,
        "filled_without_avg_price": without_avg,
    }
    if slippage:
        block["slippage_bps"] = {
            "n": len(slippage),
            "median": round(_median(slippage), 2),
            "p90": round(_p90(slippage), 2),
            "mean": round(sum(slippage) / len(slippage), 2),
        }
    return block, daily, slippage


def _equity_block(equity_rows):
    """净值归一化（窗口第一天 = 1.0）并算最大回撤。返回 (equity 块, {日期: 归一化净值})。"""
    if not equity_rows:
        return None, {}
    rows = sorted(equity_rows, key=lambda r: r["date"])
    base = rows[0]["nav"]
    nav_by_date = {}
    peak = 1.0
    max_dd = 0.0
    for row in rows:
        value = row["nav"] / base
        nav_by_date[row["date"]] = round(value, 6)
        if value > peak:
            peak = value
        drawdown = (peak - value) / peak * 100.0
        if drawdown > max_dd:
            max_dd = drawdown
    block = {"days": len(nav_by_date), "start_nav": 1.0,
             "end_nav": nav_by_date[rows[-1]["date"]], "max_dd_pct": round(max_dd, 4)}
    return block, nav_by_date


def render(payload):
    """紧凑序列化（放进 issue 正文的那一份）。"""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fit_events(payload, events, max_chars):
    """在 max_chars 以内尽量多带最近的逐笔委托。返回 (能带几条, 是否被截断)。"""
    total = len(events)
    if not total:
        return 0, False

    def size(count):
        trial = dict(payload)
        trial["order_events"] = events[-count:] if count else []
        return len(render(trial))

    if size(total) <= max_chars:
        return total, False
    if size(0) > max_chars:
        raise PipelineError("汇总部分就有 %d 字符，超过上限 %d；请缩小窗口" % (size(0), max_chars))
    low, high = 0, total
    while low < high:
        middle = (low + high + 1) // 2
        if size(middle) <= max_chars:
            low = middle
        else:
            high = middle - 1
    return low, True


def build_payload(raw_orders, raw_equity, *, pseudonym, since, until, venue, qty_unit,
                  lot_size, config, with_orders, max_chars, generated_at):
    """构造载荷。返回 (载荷, 本地报告用的数字)。不写文件、不联网。"""
    kept, equity, counters = normalize(raw_orders, raw_equity, qty_unit, lot_size)
    orders_block, daily, _slippage = aggregate(kept, lot_size)
    equity_block, nav_by_date = _equity_block(equity)
    clean_conf, config_dropped = clean_config(config)
    if config_dropped:
        bump(counters, "config_keys_dropped")

    rows = []
    for day in sorted(daily):
        row = daily[day]
        row["notional"] = round(row["notional"], 2)
        row["fee"] = round(row["fee"], 2)
        rows.append(row)
    for day in sorted(nav_by_date):
        if day not in daily:
            rows.append({"date": day, "orders": 0, "filled": 0, "notional": 0.0, "fee": 0.0})
    rows.sort(key=lambda r: r["date"])
    for row in rows:
        if row["date"] in nav_by_date:
            row["nav"] = nav_by_date[row["date"]]
    trimmed = 0
    if len(rows) > MAX_DAILY:
        trimmed = len(rows) - MAX_DAILY
        rows = rows[-MAX_DAILY:]

    first = kept[0]["ts"] if kept else ""
    last = kept[-1]["ts"] if kept else ""
    seed = "|".join([pseudonym, since, until, str(len(kept)), first, last,
                     "%.2f" % orders_block["filled_notional"],
                     str(orders_block["filled_shares"])])
    batch_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

    payload = {
        "schema": SCHEMA,
        "batch_id": batch_id,
        "pseudonym": pseudonym,
        "generated_at": generated_at,
        "window": {"since": since, "until": until},
        "venue": venue,
        "unit": {"qty": "shares", "lot_size": lot_size, "declared_by_adapter": qty_unit},
        "input": {"orders_seen": len(raw_orders), "orders_kept": len(kept),
                  "equity_points": len(nav_by_date), "dropped": dict(sorted(counters.items())),
                  "daily_trimmed": trimmed},
        "orders": orders_block,
    }
    if clean_conf:
        payload["config"] = clean_conf
    if equity_block is not None:
        payload["equity"] = equity_block
    if rows:
        payload["daily"] = rows
    if with_orders:
        # 先把两个定长键放进载荷，截断搜索算出来的长度才和最终长度一致
        payload["order_events_total"] = len(kept)
        payload["order_events_truncated"] = True
        count, truncated = _fit_events(payload, kept, max_chars)
        payload["order_events"] = kept[-count:] if count else []
        payload["order_events_truncated"] = truncated

    local = {
        "orders_seen": len(raw_orders),
        "orders_kept": len(kept),
        "equity_points": len(nav_by_date),
        "counters": counters,
        "orders": orders_block,
        "equity": equity_block,
        "events_included": len(payload.get("order_events", [])) if with_orders else 0,
        "events_total": len(kept),
    }
    return payload, local
