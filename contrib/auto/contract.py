# -*- coding: utf-8 -*-
"""贡献数据契约（contrib.auto.v1）：适配器产出什么、哪些字段能进公开载荷、怎么校验。

设计要点
--------
* **白名单，不是黑名单**：载荷里出现的每个键都来自本文件。适配器多给的字段一律丢掉
  并计数，不做「看起来敏感就删」的启发式判断 —— 启发式会漏，白名单不会。
* **自由文本只接受小写短标识**（reason / strategy / venue / config 的键和值）：
  匹配 ``^[a-z0-9][a-z0-9_.-]{0,23}$``。带空格、冒号、@、中文的写法一律丢掉，
  账号、姓名、备注、路径没有路径进载荷。
* **数量统一成股**：适配器声明 ``qty_unit`` 是 shares 还是 lots，载荷里永远是股，
  并记下适配器声明的原单位，汇总时能看出谁把单位填错了。
* **状态由成交量决定**：声明的状态和成交数量对不上时以成交数量为准
  （部分成交后撤单 → partial），完全对不上的整条丢掉。
* **只用标准库**，不联网，不读环境变量。
"""
import re

from contrib.export_trades import INF, LOT_BUCKETS, norm_side, parse_date

SCHEMA = "contrib.auto.v1"
POOL_SCHEMA = "contrib.pool.v1"

ORDER_KEYS = ("ts", "code", "side", "qty", "price", "filled_qty", "avg_price",
              "status", "reason", "order_type", "fee", "ref_price", "strategy")
EQUITY_KEYS = ("date", "nav")
STATUSES = ("filled", "partial", "rejected", "expired", "cancelled")
UNFILLED = ("rejected", "expired", "cancelled")
ORDER_TYPES = ("limit", "market", "auction")

MAX_PRICE = 100000.0
MAX_SHARES = 10 ** 9
MAX_FEE = 10 ** 7

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,23}$")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")
CODE_RE = re.compile(r"^[0-9]{6}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{7,39}$")

PAYLOAD_REQUIRED = ("schema", "batch_id", "pseudonym", "generated_at", "window",
                    "venue", "unit", "input", "orders")
PAYLOAD_OPTIONAL = ("config", "equity", "daily", "order_events",
                    "order_events_total", "order_events_truncated")


def bump(counter, key):
    """计数器加一（counter 为 None 时什么都不做）。"""
    if counter is not None:
        counter[key] = counter.get(key, 0) + 1


def _num(value):
    """转成有限浮点数；bool / None / 解析不了 / NaN / inf 一律返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        out = float(value)
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            out = float(text)
        except ValueError:
            return None
    if not abs(out) < INF:
        return None
    return out


def _shares(value, qty_unit, lot_size):
    """数量 -> 整数股；单位是 lots 时乘 lot_size。非法值返回 None。"""
    out = _num(value)
    if out is None or out < 0:
        return None
    if qty_unit == "lots":
        out = out * lot_size
    if out > MAX_SHARES:
        return None
    rounded = round(out)
    if abs(out - rounded) > 1e-6:
        return None
    return int(rounded)


def _price(value):
    """价格 -> 四位小数的正数；非法值返回 None。"""
    out = _num(value)
    if out is None or not 0 < out < MAX_PRICE:
        return None
    return round(out, 4)


def _slug(value):
    text = str(value).strip().lower() if value is not None else ""
    return text if SLUG_RE.match(text) else None


def _norm_ts(value, cache):
    """时间 -> ``YYYY-MM-DDTHH:MM``（适配器本地时间，不带时区）。"""
    if value is None:
        return None
    moment = parse_date(str(value).strip(), cache)
    if moment is None:
        return None
    return moment.strftime("%Y-%m-%dT%H:%M")


def clean_order(raw, qty_unit, lot_size, cache, warn=None):
    """校验并规整一条委托记录。

    返回 ``(记录, None)`` 或 ``(None, 丢弃原因)``。记录里值为 None 的键已经去掉，
    数量永远是股，状态由成交数量决定。非致命的脏字段（自由文本、参考价、类型）
    降级成缺省并记进 ``warn``。
    """
    if not isinstance(raw, dict):
        return None, "not_a_record"
    if warn is not None and any(k not in ORDER_KEYS for k in raw):
        bump(warn, "extra_fields")
    ts = _norm_ts(raw.get("ts"), cache)
    if ts is None:
        return None, "bad_ts"
    code = str(raw.get("code", "")).strip()
    if not CODE_RE.match(code):
        return None, "bad_code"
    side = norm_side(raw.get("side", ""))
    if side is None:
        return None, "bad_side"
    qty = _shares(raw.get("qty"), qty_unit, lot_size)
    if not qty:
        return None, "bad_qty"
    price = _price(raw.get("price"))
    if price is None:
        return None, "bad_price"
    declared = str(raw.get("status", "") or "").strip().lower()
    if declared and declared not in STATUSES:
        return None, "bad_status"
    has_filled = "filled_qty" in raw and str(raw.get("filled_qty")).strip() != ""
    if has_filled:
        filled = _shares(raw.get("filled_qty"), qty_unit, lot_size)
        if filled is None:
            return None, "bad_filled_qty"
    elif declared in ("", "filled"):
        filled = qty
    elif declared in UNFILLED:
        filled = 0
    else:
        return None, "bad_filled_qty"
    if filled > qty:
        return None, "inconsistent"
    if filled == qty:
        status = "filled"
    elif filled > 0:
        status = "partial"
    elif declared in UNFILLED:
        status = declared
    else:
        return None, "inconsistent"

    fee = _num(raw.get("fee", 0.0))
    if fee is None or abs(fee) > MAX_FEE:
        return None, "bad_fee"

    avg_price = None
    if filled > 0 and str(raw.get("avg_price", "")).strip() != "":
        avg_price = _price(raw.get("avg_price"))
        if avg_price is None:
            return None, "bad_avg_price"
    ref_price = None
    if str(raw.get("ref_price", "")).strip() != "":
        ref_price = _price(raw.get("ref_price"))
        if ref_price is None:
            bump(warn, "bad_ref_price")
    reason = _slug(raw.get("reason"))
    if raw.get("reason") not in (None, "") and reason is None:
        bump(warn, "bad_reason")
    strategy = _slug(raw.get("strategy"))
    if raw.get("strategy") not in (None, "") and strategy is None:
        bump(warn, "bad_strategy")
    order_type = str(raw.get("order_type", "") or "").strip().lower() or None
    if order_type is not None and order_type not in ORDER_TYPES:
        bump(warn, "bad_order_type")
        order_type = None

    rec = {"ts": ts, "code": code, "side": side, "qty": qty, "price": price,
           "filled_qty": filled, "status": status, "fee": round(fee, 2)}
    if avg_price is not None:
        rec["avg_price"] = avg_price
    if ref_price is not None:
        rec["ref_price"] = ref_price
    if reason is not None:
        rec["reason"] = reason
    if strategy is not None:
        rec["strategy"] = strategy
    if order_type is not None:
        rec["order_type"] = order_type
    return rec, None


def clean_equity(raw, cache):
    """校验一条每日净值记录 -> ``{"date": ..., "nav": ...}`` 或丢弃原因。"""
    if not isinstance(raw, dict):
        return None, "not_a_record"
    moment = parse_date(str(raw.get("date", "")).strip(), cache) if raw.get("date") else None
    if moment is None:
        return None, "bad_date"
    nav = _num(raw.get("nav"))
    if nav is None or not 0 < nav < INF:
        return None, "bad_nav"
    return {"date": moment.strftime("%Y-%m-%d"), "nav": nav}, None


def clean_config(raw):
    """策略参数：键必须是小写短标识，值只能是有限数字、布尔或小写短标识。

    返回 ``(干净的字典, 丢掉的键数)``。嵌套结构、路径、URL、中文一律丢掉。
    """
    out = {}
    dropped = 0
    if not isinstance(raw, dict):
        return out, 1 if raw is not None else 0
    for key, value in raw.items():
        name = str(key).strip().lower()
        if not KEY_RE.match(name):
            dropped += 1
            continue
        if isinstance(value, bool):
            out[name] = value
        elif isinstance(value, (int, float)):
            number = _num(value)
            if number is None:
                dropped += 1
            else:
                out[name] = int(number) if number == int(number) and abs(number) < 1e15 else number
        else:
            text = _slug(value)
            if text is None:
                dropped += 1
            else:
                out[name] = text
    return out, dropped


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < INF


def validate_payload(payload):
    """维护者侧：校验一份提交进来的载荷。返回错误列表（空 = 通过）。

    载荷来自公开 issue，是**不可信输入**：只做结构与范围校验，不执行其中任何东西。
    逐笔事件用 :func:`clean_order` 重新过一遍，要求结果与原样完全一致 ——
    也就是「只有我们自己的管线能生成的东西才算数」。
    """
    errors = []
    if not isinstance(payload, dict):
        return ["载荷不是 JSON 对象"]
    if payload.get("schema") != SCHEMA:
        return ["schema 不是 " + SCHEMA]
    for key in payload:
        if key not in PAYLOAD_REQUIRED and key not in PAYLOAD_OPTIONAL:
            errors.append("多余的顶层键：" + str(key)[:24])
    for key in PAYLOAD_REQUIRED:
        if key not in payload:
            errors.append("缺顶层键：" + key)
    if errors:
        return errors
    for key in ("batch_id", "pseudonym"):
        if not ID_RE.match(str(payload.get(key, ""))):
            errors.append(key + " 不是合法标识")
    if not isinstance(payload.get("generated_at"), str) or len(payload["generated_at"]) > 40:
        errors.append("generated_at 不是短字符串")
    window = payload.get("window")
    if not isinstance(window, dict) or set(window) != {"since", "until"}:
        errors.append("window 必须是 {since, until}")
    else:
        cache = {}
        since = parse_date(str(window["since"]), cache)
        until = parse_date(str(window["until"]), cache)
        if since is None or until is None or since > until:
            errors.append("window 的日期非法或 since > until")
    if not SLUG_RE.match(str(payload.get("venue", ""))):
        errors.append("venue 不是小写短标识")
    unit = payload.get("unit")
    if not isinstance(unit, dict) or unit.get("qty") != "shares":
        errors.append("unit.qty 必须是 shares")
    elif not _is_count(unit.get("lot_size")) or unit["lot_size"] < 1:
        errors.append("unit.lot_size 必须是正整数")
    elif str(unit.get("declared_by_adapter", "")) not in ("shares", "lots"):
        errors.append("unit.declared_by_adapter 必须是 shares 或 lots")
    errors.extend(_validate_orders_block(payload.get("orders")))
    errors.extend(_validate_input_block(payload.get("input")))
    if "config" in payload:
        clean, dropped = clean_config(payload["config"])
        if dropped or clean != payload["config"]:
            errors.append("config 里有不合法的键或值")
    if payload.get("equity") is not None:
        errors.extend(_validate_equity_block(payload.get("equity")))
    if "daily" in payload:
        errors.extend(_validate_daily(payload["daily"]))
    if "order_events" in payload:
        errors.extend(_validate_events(payload, payload["order_events"]))
    if "order_events_truncated" in payload and not isinstance(payload["order_events_truncated"], bool):
        errors.append("order_events_truncated 必须是布尔")
    if "order_events_total" in payload and not _is_count(payload["order_events_total"]):
        errors.append("order_events_total 必须是非负整数")
    return errors


def _validate_orders_block(block):
    errors = []
    if not isinstance(block, dict):
        return ["orders 不是对象"]
    allowed = {"total", "filled_orders", "by_status", "by_type", "unfilled_reasons",
               "by_lots_bucket", "filled_shares", "ordered_shares", "filled_notional",
               "fee_total", "fill_rate", "share_fill_rate", "slippage_bps",
               "filled_without_avg_price"}
    for key in block:
        if key not in allowed:
            errors.append("orders 里多余的键：" + str(key)[:24])
    for key in ("total", "filled_orders", "filled_shares", "ordered_shares",
                "filled_without_avg_price"):
        if not _is_count(block.get(key)):
            errors.append("orders." + key + " 必须是非负整数")
    for key in ("filled_notional", "fee_total"):
        if not _is_number(block.get(key)):
            errors.append("orders." + key + " 必须是数字")
    for key in ("fill_rate", "share_fill_rate"):
        value = block.get(key)
        if not _is_number(value) or not 0 <= value <= 1:
            errors.append("orders." + key + " 必须在 0 到 1 之间")
    for key, allowed_keys in (("by_status", STATUSES), ("by_type", ORDER_TYPES)):
        sub = block.get(key)
        if not isinstance(sub, dict):
            errors.append("orders." + key + " 不是对象")
            continue
        for name, value in sub.items():
            if name not in allowed_keys or not _is_count(value):
                errors.append("orders." + key + " 里有非法项")
                break
    reasons = block.get("unfilled_reasons")
    if not isinstance(reasons, dict):
        errors.append("orders.unfilled_reasons 不是对象")
    else:
        for name, value in reasons.items():
            if not SLUG_RE.match(str(name)) or not _is_count(value):
                errors.append("orders.unfilled_reasons 里有非法项")
                break
    buckets = block.get("by_lots_bucket")
    if not isinstance(buckets, list) or len(buckets) != len(LOT_BUCKETS):
        errors.append("orders.by_lots_bucket 必须有 " + str(len(LOT_BUCKETS)) + " 桶")
    else:
        for row, (name, _lo, _hi) in zip(buckets, LOT_BUCKETS):
            if not isinstance(row, dict) or row.get("lots_bucket") != name:
                errors.append("orders.by_lots_bucket 桶名或顺序不对")
                break
            for key in ("orders", "filled_orders", "ordered_shares", "filled_shares"):
                if not _is_count(row.get(key)):
                    errors.append("orders.by_lots_bucket." + key + " 必须是非负整数")
                    break
            if not _is_number(row.get("notional")):
                errors.append("orders.by_lots_bucket.notional 必须是数字")
                break
    slip = block.get("slippage_bps")
    if slip is not None:
        if not isinstance(slip, dict) or set(slip) != {"n", "median", "p90", "mean"}:
            errors.append("orders.slippage_bps 结构不对")
        elif not _is_count(slip["n"]) or not all(_is_number(slip[k]) for k in ("median", "p90", "mean")):
            errors.append("orders.slippage_bps 的值非法")
    return errors


INPUT_KEYS = ("orders_seen", "orders_kept", "equity_points", "dropped", "daily_trimmed")


def _validate_input_block(block):
    if not isinstance(block, dict):
        return ["input 不是对象"]
    errors = []
    for key in block:
        if key not in INPUT_KEYS:
            errors.append("input 里多余的键：" + str(key)[:24])
    for key in ("orders_seen", "orders_kept", "equity_points", "daily_trimmed"):
        if key in block and not _is_count(block[key]):
            errors.append("input." + key + " 必须是非负整数")
    for key in ("orders_seen", "orders_kept", "equity_points"):
        if key not in block:
            errors.append("input 缺键：" + key)
    dropped = block.get("dropped")
    if not isinstance(dropped, dict):
        errors.append("input.dropped 不是对象")
    else:
        for name, value in dropped.items():
            if not SLUG_RE.match(str(name)) or not _is_count(value):
                errors.append("input.dropped 里有非法项")
                break
    return errors


def _validate_equity_block(block):
    if not isinstance(block, dict):
        return ["equity 不是对象"]
    errors = []
    if set(block) != {"days", "start_nav", "end_nav", "max_dd_pct"}:
        return ["equity 的键不对"]
    if not _is_count(block["days"]):
        errors.append("equity.days 必须是非负整数")
    for key in ("start_nav", "end_nav"):
        if not _is_number(block[key]) or block[key] <= 0:
            errors.append("equity." + key + " 必须是正数")
    if not _is_number(block["max_dd_pct"]) or block["max_dd_pct"] < 0:
        errors.append("equity.max_dd_pct 必须是非负数")
    return errors


def _validate_daily(rows):
    if not isinstance(rows, list) or len(rows) > 4000:
        return ["daily 必须是列表且不超过 4000 行"]
    errors = []
    cache = {}
    for row in rows:
        if not isinstance(row, dict):
            return ["daily 里有非对象行"]
        for key in row:
            if key not in ("date", "nav", "orders", "filled", "notional", "fee"):
                return ["daily 里有多余的键：" + str(key)[:24]]
        if parse_date(str(row.get("date", "")), cache) is None:
            return ["daily 里的日期非法"]
        for key in ("orders", "filled"):
            if not _is_count(row.get(key)):
                return ["daily." + key + " 必须是非负整数"]
        for key in ("notional", "fee"):
            if not _is_number(row.get(key)):
                return ["daily." + key + " 必须是数字"]
        if "nav" in row and (not _is_number(row["nav"]) or row["nav"] <= 0):
            return ["daily.nav 必须是正数"]
    return errors


def _validate_events(payload, events):
    if not isinstance(events, list) or len(events) > 20000:
        return ["order_events 必须是列表且不超过 20000 条"]
    lot_size = payload["unit"]["lot_size"]
    cache = {}
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            return ["order_events[%d] 不是对象" % index]
        for key in event:
            if key not in ORDER_KEYS:
                return ["order_events[%d] 有多余的键" % index]
        clean, why = clean_order(event, "shares", lot_size, cache)
        if clean is None:
            return ["order_events[%d] 非法：%s" % (index, why)]
        if clean != event:
            return ["order_events[%d] 与管线规整后的结果不一致" % index]
    return []
