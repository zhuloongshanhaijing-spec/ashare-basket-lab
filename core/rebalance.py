# -*- coding: utf-8 -*-
"""等权再平衡：目标手数、买卖阈值、漂移只卖不买。

规则：
- 到周期（距上次再平衡 >= period_days）才重建目标池；周期内目标池冻结。
- 持仓市值 > 目标 x sell_ratio -> 卖到目标；< 目标 x buy_ratio -> 买到目标。
- 漂移（某只 > 目标 x sell_ratio、< 目标 x drift_low_ratio、或已不在目标池）
  在非周期日也成立，但**只允许卖出**（降风险），不加仓。
- 目标内但持仓为零的标的按目标补回（补仓）。
"""
from typing import Dict, Iterable, List, Mapping, Optional

from .config import RebalanceConfig


def target_lots(target_value: float, price: float, lot_size: int = 100) -> int:
    if price <= 0:
        return 0
    return int(float(target_value) // (float(price) * int(lot_size)))


def held_value(lots: int, price: float, lot_size: int = 100) -> float:
    return float(lots) * float(price) * int(lot_size)


def has_drift(positions: Mapping[str, int], targets: Mapping[str, Mapping[str, float]],
              quotes: Mapping[str, Mapping[str, float]], cfg: RebalanceConfig) -> bool:
    for code, lots in positions.items():
        px = float((quotes.get(code) or {}).get("price") or 0.0)
        if px <= 0:
            continue
        val = held_value(int(lots), px, cfg.lot_size)
        t = targets.get(code)
        if (t is None
                or val > float(t["target_value"]) * cfg.sell_ratio
                or val < float(t["target_value"]) * cfg.drift_low_ratio):
            return True
    return False


def build_intents(positions: Mapping[str, int], targets: Iterable[Mapping[str, object]],
                  quotes: Mapping[str, Mapping[str, float]], cfg: RebalanceConfig,
                  *, due: bool, arm: str = "basket",
                  exclude_from_buy: Iterable[str] = ()) -> List[Dict[str, object]]:
    """-> 意图列表。due=False 时只产出卖出意图。"""
    tgt = {str(t["code"]): t for t in targets}
    nobuy = {str(c) for c in exclude_from_buy}
    out: List[Dict[str, object]] = []
    drift = has_drift(positions, tgt, quotes, cfg)
    if not due and not drift:
        return out
    for code, t in tgt.items():
        px = float((quotes.get(code) or {}).get("price") or t["price"])
        if px <= 0:
            continue
        cur = int(positions.get(code, 0))
        cur_val = held_value(cur, px, cfg.lot_size)
        tv = float(t["target_value"])
        if cur_val > tv * cfg.sell_ratio:
            lots = cur - target_lots(tv, px, cfg.lot_size)
            if lots > 0:
                out.append({"arm": arm, "market": "stock", "code": code, "action": "trim",
                            "side": "long", "lots": lots, "price": px,
                            "expected_gross_pct": cfg.expected_gross_pct,
                            "reason": "持仓市值 %.0f > 目标 %.0f x %.1f" % (cur_val, tv, cfg.sell_ratio)})
        elif cur_val < tv * cfg.buy_ratio and due and code not in nobuy:
            lots = target_lots(tv, px, cfg.lot_size) - cur
            if lots > 0:
                out.append({"arm": arm, "market": "stock", "code": code, "action": "open",
                            "side": "long", "lots": lots, "price": px,
                            "expected_gross_pct": cfg.expected_gross_pct,
                            "reason": "持仓市值 %.0f < 目标 %.0f x %.1f" % (cur_val, tv, cfg.buy_ratio)})
    for code, lots in positions.items():
        if code in tgt or int(lots) <= 0:
            continue
        px = float((quotes.get(code) or {}).get("price") or 0.0)
        if px <= 0:
            continue
        out.append({"arm": arm, "market": "stock", "code": code, "action": "close",
                    "side": "long", "lots": int(lots), "price": px,
                    "expected_gross_pct": cfg.expected_gross_pct,
                    "reason": "已不在目标池，清仓"})
    return out
