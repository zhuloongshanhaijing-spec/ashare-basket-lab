# -*- coding: utf-8 -*-
"""把归因账本 + 持仓汇总成一份可读报告。

⚠️ 报告只汇总**账本里记的成交**。它不是「赚了多少」的权威口径 —— 权威口径是
市场自己的成交记录。本模块的价值是「每笔钱对应哪条决策」，不是盈亏审计。
"""
from typing import Dict, Iterable, List, Mapping

from .config import CostConfig


def build(records: Iterable[Mapping[str, object]], positions: Mapping[str, int],
          prices: Mapping[str, float], cost_cfg: CostConfig,
          lot_size: int = 100) -> Dict[str, object]:
    arms: Dict[str, Dict[str, float]] = {}
    for r in records:
        if r.get("type") != "fill":
            continue
        arm = str(r.get("arm") or "?")
        a = arms.setdefault(arm, {"buy": 0.0, "sell": 0.0, "fee": 0.0, "fills": 0})
        amount = float(r.get("amount") or 0.0)
        fee = float(r.get("fee") or 0.0)
        if str(r.get("side")) == "buy":
            a["buy"] += amount
        else:
            a["sell"] += amount
        a["fee"] += fee
        a["fills"] += 1
    market_value = sum(float(lots) * float(prices.get(code, 0.0)) * int(lot_size)
                       for code, lots in positions.items())
    return {"arms": arms, "positions": dict(positions), "market_value": market_value}


def render(rep: Mapping[str, object]) -> str:
    lines: List[str] = []
    lines.append("# 归因报告")
    lines.append("")
    lines.append("| 臂 | 成交笔数 | 买入金额 | 卖出金额 | 费用 |")
    lines.append("|---|---|---|---|---|")
    arms = rep.get("arms") or {}
    for arm in sorted(arms):
        a = arms[arm]
        lines.append("| %s | %d | %.2f | %.2f | %.2f |" % (
            arm, a["fills"], a["buy"], a["sell"], a["fee"]))
    if not arms:
        lines.append("| （无成交） | 0 | 0.00 | 0.00 | 0.00 |")
    lines.append("")
    lines.append("持仓 %d 只，合计市值 %.2f" % (len(rep.get("positions") or {}),
                                        float(rep.get("market_value") or 0.0)))
    lines.append("")
    lines.append("> 本表只汇总账本里记录的成交，不是盈亏审计。")
    return "\n".join(lines) + "\n"
