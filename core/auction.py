# -*- coding: utf-8 -*-
"""开盘集合竞价限价买单：委托价、笔数上限、成交判定。

成交判定用**手数差**，不是「账户是否持有该标的」：
  成交手数 = min(委托手数, 成交后手数 − 挂单前手数)
原因：如果同一标的被别的策略持有，「持有该标的」这个判据会把**没成交的委托**
误记成成交，随后卖出环节会卖掉别人的仓位。挂单前手数读不到时**不登记**
（宁可漏记也不误记）。
"""
from typing import Dict, Iterable, List, Mapping, Optional

from .config import AuctionConfig


def build_bids(candidates: Iterable[str], prev_closes: Mapping[str, float],
               quotes: Mapping[str, Mapping[str, float]], cfg: AuctionConfig,
               *, committed: float = 0.0, lot_size: int = 100) -> List[Dict[str, object]]:
    """-> [{code, price, lots, prev_close}]。到笔数上限即停，不去撞市场限速。"""
    bids: List[Dict[str, object]] = []
    total = float(committed)
    for code in candidates:
        code = str(code)
        pc = float(prev_closes.get(code) or 0.0)
        if pc <= 0:
            continue
        px = round(pc * cfg.bid_ratio, 2)
        if px <= 0 or px > cfg.max_price:
            continue
        cost = px * int(lot_size) * int(cfg.lots_per_order)
        if total + cost > float(cfg.committed_cap):
            continue
        q = float((quotes.get(code) or {}).get("price") or 0.0)
        if q > 0 and abs(q / pc - 1.0) > cfg.quote_crosscheck:
            continue  # 参考价与昨收差太大，数据可疑，跳过
        if len(bids) >= int(cfg.max_orders_per_window):
            break
        bids.append({"code": code, "price": px, "lots": int(cfg.lots_per_order),
                     "prev_close": pc})
        total += cost
    return bids


def settle(bids: Iterable[Mapping[str, object]], lots_before: Mapping[str, Optional[int]],
           lots_after: Mapping[str, int], lot_size: int = 100) -> List[Dict[str, object]]:
    """-> 成交列表 [{code, lots, price, prev_close, amount}]。"""
    fills: List[Dict[str, object]] = []
    for b in bids:
        code = str(b["code"])
        lb = lots_before.get(code)
        if lb is None:
            continue  # 挂单前手数未知：无法判断，不登记
        got = int(lots_after.get(code, 0)) - int(lb)
        my_lots = int(b["lots"])
        if got >= 1 and my_lots >= 1:
            lots = min(my_lots, got)
            fills.append({"code": code, "lots": lots, "price": float(b["price"]),
                          "prev_close": float(b["prev_close"]),
                          "amount": float(b["price"]) * int(lot_size) * lots})
    return fills
