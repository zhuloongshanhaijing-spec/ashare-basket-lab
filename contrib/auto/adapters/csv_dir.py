# -*- coding: utf-8 -*-
"""参考适配器：读一个目录里的 CSV / JSONL 导出。

这是**骨架**，不是任何平台的对接 —— 本仓库不提供任何平台的对接代码，也不提供
对接说明。怎么从你自己的账户拿到数据，是你自己的事，风险你自己承担。

你要做的事：照着这个文件写一个 Adapter，用你自己的方式（你自己的 API、导出文件、
数据库、或者任何你愿意写的东西）产出下面两种记录：

    class Adapter:
        name = "my-account"
        qty_unit = "shares"      # 数量单位：shares（股）或 lots（手）
        lot_size = 100           # 1 手 = 多少股
        venue = "sim"            # 公开的场所标签，随便起，别写你的账号
        def config(self):        # 可选：你跑的策略参数（会公开）
            return {"pool_size": 50, "rebalance_days": 7}
        def orders(self, since, until):   # 必填：逐条产出委托记录
            yield {...}
        def equity(self, since, until):   # 可选：逐条产出每日净值
            yield {"date": "2026-12-01", "nav": 1.02}

委托记录的键（多的键会被丢掉并计数）：

    ts          下单或成交时间，字符串，能被解析成日期时间
    code        6 位数字代码
    side        buy / sell（也认 买入 / 卖出）
    qty         委托数量（单位看 qty_unit）
    price       委托价
    filled_qty  成交数量（没有这一列时：有状态就按状态推，没有状态就当全部成交）
    avg_price   成交均价（可选；有 filled_qty 时用来算成交金额和偏离）
    status      filled / partial / rejected / expired / cancelled（可选）
    reason      没成交的原因，小写短标识（可选）
    order_type  limit / market / auction（可选）
    fee         费用（可选，默认 0）
    ref_price   下单时的参考价（可选；有它才能算成交价偏离）
    strategy    策略或臂的名字，小写短标识（可选）

本文件只读白名单里的列：表头里带账号、姓名、持仓、市值之类的列**根本不会被读进内存里的记录**。
文件名里带 auth / cookie / key / token / secret / password / credential / session 的文件
直接跳过，连打开都不打开。
"""
import os

from contrib.export_trades import (check_path, dropped_columns, norm_side, parse_date,
                                   read_rows)

ORDER_ALIASES = {
    "ts": ("ts", "datetime", "time", "委托时间", "下单时间", "成交时间", "日期时间"),
    "date": ("date", "日期", "成交日期"),
    "code": ("code", "代码", "symbol", "ticker"),
    "side": ("side", "方向", "买卖", "action"),
    "qty": ("qty", "quantity", "volume", "数量", "委托数量", "委托量"),
    "price": ("price", "委托价", "委托价格", "价格", "成交价"),
    "filled_qty": ("filled_qty", "filled", "成交数量", "成交量", "已成交", "已成交数量"),
    "avg_price": ("avg_price", "成交均价", "均价"),
    "status": ("status", "状态", "委托状态"),
    "reason": ("reason", "原因", "废单原因", "拒绝原因"),
    "order_type": ("order_type", "类型", "委托类型", "方式"),
    "fee": ("fee", "费用", "手续费", "commission"),
    "ref_price": ("ref_price", "参考价", "昨收", "前收", "prev_close", "上一收盘价"),
    "strategy": ("strategy", "策略", "臂", "arm"),
}
EQUITY_ALIASES = {
    "date": ("date", "日期", "净值日期"),
    "nav": ("equity", "净值", "nav", "total", "总资产", "总市值", "权益"),
}
STATUS_MAP = {
    "filled": "filled", "已成交": "filled", "全部成交": "filled", "成交": "filled",
    "partial": "partial", "部分成交": "partial", "部成": "partial",
    "rejected": "rejected", "废单": "rejected", "拒绝": "rejected", "被拒绝": "rejected",
    "expired": "expired", "已过期": "expired", "超时": "expired",
    "cancelled": "cancelled", "已撤单": "cancelled", "已撤销": "cancelled", "撤单": "cancelled",
}
TYPE_MAP = {
    "limit": "limit", "限价": "limit",
    "market": "market", "市价": "market",
    "auction": "auction", "集合竞价": "auction", "竞价": "auction",
}
REASON_MAP = {
    "价格笼子": "price_limit", "涨停": "limit_up", "跌停": "limit_down",
    "资金不足": "insufficient_cash", "余额不足": "insufficient_cash",
    "持仓不足": "insufficient_position", "可用持仓不足": "insufficient_position",
    "无对手盘": "no_liquidity", "流动性不足": "no_liquidity",
    "风控": "risk_gate", "超出限额": "risk_gate", "超出单笔上限": "risk_gate",
    "超时": "timeout", "已过期": "timeout", "撤单": "cancelled",
}
SLUG_CHARS = ("abcdefghijklmnopqrstuvwxyz"
              + "".join(chr(48 + i) for i in range(10))
              + "_.-")


def _pick(row, aliases):
    for alias in aliases:
        for key in row:
            if key is not None and str(key).strip().lower() == alias:
                return row[key]
    return None


def _is_slug(text):
    return bool(text) and len(text) <= 24 and all(ch in SLUG_CHARS for ch in text)


def _map(table, value):
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in table:
        return table[text.lower()]
    if text in table:
        return table[text]
    low = text.lower()
    return low if _is_slug(low) else None


class Adapter:
    """把一个目录里的导出文件变成委托记录和净值记录。

    用法：python3 -m contrib.auto --adapter contrib/auto/adapters/csv_dir.py \
              --adapter-arg dir=我的导出目录

    文件名里带 equity / nav / 净值 的当作净值文件，其余 .csv / .jsonl 当作委托文件。
    """

    name = "csv-dir"
    qty_unit = "shares"
    lot_size = 100
    venue = "sim"
    sensitive_columns_skipped = 0

    def __init__(self, dir="."):
        self.dir = dir

    def config(self):
        return {}

    def _files(self, want_equity):
        out = []
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            return out
        for name in names:
            low = name.lower()
            if not (low.endswith(".csv") or low.endswith(".jsonl")):
                continue
            is_equity = ("equity" in low) or ("nav" in low) or ("净值" in name)
            if is_equity != want_equity:
                continue
            path = os.path.join(self.dir, name)
            if os.path.isfile(path) and not check_path(path):
                out.append(path)
        return out

    def _rows(self, path):
        rows, header = read_rows(path)
        self.sensitive_columns_skipped += len(dropped_columns(rows, header))
        return rows

    def _order(self, row):
        record = {}
        ts = _pick(row, ORDER_ALIASES["ts"])
        if ts is None or str(ts).strip() == "":
            ts = _pick(row, ORDER_ALIASES["date"])
        if ts is None:
            return None
        record["ts"] = str(ts).strip()
        for field in ("code", "qty", "price", "filled_qty", "avg_price", "fee", "ref_price"):
            value = _pick(row, ORDER_ALIASES[field])
            if value is not None and str(value).strip() != "":
                record[field] = value
        side = norm_side(_pick(row, ORDER_ALIASES["side"]) or "")
        if side is None:
            side = norm_side(row.get("type", "") or "")
        if side is None:
            return None
        record["side"] = side
        status = _map(STATUS_MAP, _pick(row, ORDER_ALIASES["status"]))
        if status is not None:
            record["status"] = status
        order_type = _map(TYPE_MAP, _pick(row, ORDER_ALIASES["order_type"]))
        if order_type is not None:
            record["order_type"] = order_type
        reason = _map(REASON_MAP, _pick(row, ORDER_ALIASES["reason"]))
        if reason is not None:
            record["reason"] = reason
        strategy = _pick(row, ORDER_ALIASES["strategy"])
        if strategy is not None and _is_slug(str(strategy).strip().lower()):
            record["strategy"] = str(strategy).strip().lower()
        return record

    def orders(self, since, until):
        cache = {}
        for path in self._files(False):
            for row in self._rows(path):
                if not isinstance(row, dict):
                    continue
                record = self._order(row)
                if record is None:
                    continue
                moment = parse_date(record["ts"], cache)
                if moment is None or not since <= moment.date() <= until:
                    continue
                yield record

    def equity(self, since, until):
        cache = {}
        for path in self._files(True):
            for row in self._rows(path):
                if not isinstance(row, dict):
                    continue
                day = _pick(row, EQUITY_ALIASES["date"])
                nav = _pick(row, EQUITY_ALIASES["nav"])
                if day is None or nav is None:
                    continue
                moment = parse_date(str(day).strip(), cache)
                if moment is None or not since <= moment.date() <= until:
                    continue
                yield {"date": moment.strftime("%Y-%m-%d"), "nav": nav}
