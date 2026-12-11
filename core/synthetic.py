# -*- coding: utf-8 -*-
"""合成样本数据生成器 —— **合成数据，非真实行情**。

用途：让没有账户、没有网络的人也能一条命令跑通全链路。
这里的每一个价格、成交量、代码都是固定随机种子算出来的，**不对应任何真实标的**，
也**不能**用来推断任何策略在真实市场的表现。

确定性：只用 `random.Random(seed).random()`，不调用 choice / shuffle / randint，
所以同一 seed 在不同 Python 3 版本下序列一致。
"""
import datetime
import random
from typing import Dict, List, Mapping

SEED = 20260101
N_CODES = 24
N_DAYS = 90
START = datetime.date(2026, 1, 1)

# 合成数据，非真实行情。
SYNTHETIC_NOTICE = "合成数据，非真实行情"


def make_universe(n_codes: int = N_CODES, n_days: int = N_DAYS,
                  seed: int = SEED) -> Dict[str, object]:
    """-> {"bars": {code: [bar...]}, "quotes": {code: {"price": float}},
        "prev_closes": {code: float}, "auction_gap": {code: float}, "notice": str}"""
    rng = random.Random(seed)
    codes = ["SYN%04d" % i for i in range(n_codes)]
    bars: Dict[str, List[Dict[str, object]]] = {}
    quotes: Dict[str, Dict[str, float]] = {}
    prev_closes: Dict[str, float] = {}
    auction_gap: Dict[str, float] = {}
    for code in codes:
        px = 4.0 + 40.0 * rng.random()          # 4 ~ 44，一部分会被价格上限过滤掉
        vol_base = 200_000.0 * (0.3 + rng.random())
        rows: List[Dict[str, object]] = []
        for i in range(n_days):
            ret = (rng.random() - 0.5) * 0.08
            close = max(0.5, px * (1.0 + ret))
            vol = vol_base * (0.6 + 0.8 * rng.random())
            rows.append({
                "date": (START + datetime.timedelta(days=i)).isoformat(),
                "open": round(px, 4),
                "high": round(max(px, close) * 1.01, 4),
                "low": round(min(px, close) * 0.99, 4),
                "close": round(close, 4),
                "volume": round(vol, 2),
                "prev_close": round(px, 4),
            })
            px = close
        bars[code] = rows
        quotes[code] = {"price": rows[-1]["close"]}
        prev_closes[code] = rows[-2]["close"]
        # 竞价跳空：-6% ~ +2%，一半左右会落在委托价之下（即成交）
        auction_gap[code] = round(rng.random() * 0.08 - 0.06, 6)
    return {"bars": bars, "quotes": quotes, "prev_closes": prev_closes,
            "auction_gap": auction_gap, "codes": codes,
            "notice": SYNTHETIC_NOTICE}


def simulate_clearing(prev_close: float, gap: float) -> float:
    """竞价出清价（合成）：昨收 x (1 + gap)。"""
    return round(float(prev_close) * (1.0 + float(gap)), 4)
