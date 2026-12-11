# -*- coding: utf-8 -*-
"""选池：把「买哪几只、每只目标多少钱」从行情里算出来。

口径（与 docs/METHOD.md 一致）：
1. 每只标的取最近 lookback 根日线，算「成交量 x 收盘价」的**中位数**作为流动性代理；
2. 过滤：股价 > max_price 的不要、流动性中位数 < min_median_amount 的不要、
   在排除名单里的不要；
3. 按流动性中位数降序取前 top_n 只；
4. 目标市值 = target_total / 入选只数（等权）。
"""
from typing import Dict, Iterable, List, Mapping, Sequence

from .config import PoolConfig, RebalanceConfig


def liquidity_rows(bars_by_code: Mapping[str, Sequence[Mapping[str, float]]],
                   cfg: PoolConfig) -> List[Dict[str, object]]:
    """-> [{code, median_amount, close, last_date}]，按 median_amount 降序。"""
    rows: List[Dict[str, object]] = []
    for code, bars in bars_by_code.items():
        tail = list(bars)[-cfg.lookback:]
        if len(tail) < cfg.min_bars:
            continue
        amts = sorted(float(b.get("volume") or 0.0) * float(b.get("close") or 0.0)
                      for b in tail)
        med = amts[len(amts) // 2]
        close = float(tail[-1].get("close") or 0.0)
        if not close or med <= 0:
            continue
        rows.append({"code": str(code), "median_amount": med, "close": close,
                     "last_date": tail[-1].get("date")})
    rows.sort(key=lambda r: -float(r["median_amount"]))
    return rows


def select_pool(rows: Iterable[Mapping[str, object]], pool_cfg: PoolConfig,
                reb_cfg: RebalanceConfig, exclude: Iterable[str] = ()) -> List[Dict[str, object]]:
    """-> [{code, price, target_value}]，等权。"""
    ex = {str(c) for c in exclude}
    ok = [r for r in rows
          if float(r["close"]) <= pool_cfg.max_price
          and float(r["median_amount"]) >= pool_cfg.min_median_amount
          and str(r["code"]) not in ex]
    pick = ok[:pool_cfg.top_n]
    if not pick:
        return []
    per = float(reb_cfg.target_total) / len(pick)
    return [{"code": str(r["code"]), "price": float(r["close"]), "target_value": per}
            for r in pick]
