#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令跑通全链路 —— **合成数据，非真实行情**。

    python3 demo.py

全链路：选池 → 再平衡 → 集合竞价挂单模拟 → JSONL 归因 → 报告。

- 只用 Python 标准库；不联网；不下单；不读任何账户凭据。
- 数据由 `core/synthetic.py` 用固定随机种子生成，**不对应任何真实标的**，
  跑出来的数字**不能**用来推断任何策略在真实市场的表现。
- 输出里有一行 `KNOWN ...`，`selfcheck.py` 会重跑并核对它。
"""
import os
import sys
from dataclasses import replace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from core import attribution, auction, config as C, gate, pool, rebalance, report, synthetic  # noqa: E402

NOTICE = "合成数据，非真实行情"

# demo 自己挑一组「演示规模」的参数：核心的默认值是给真实使用准备的，
# 这里改小是为了让单笔金额落在集中度上限之内。
POOL = replace(C.POOL, top_n=8)
REB = replace(C.REBALANCE, target_total=250_000.0)
COST = C.COST
RISK = replace(C.RISK, budget=1_000_000.0)
AUC = replace(C.AUCTION, max_orders_per_window=6, committed_cap=60_000.0)


class _Clock:
    """合成时钟：让账本内容可复现。"""

    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return "2026-04-01 09:%02d:%02d" % (30 + self.n // 60, self.n % 60)


def run(out_dir=None):
    """跑一遍全链路，返回已知数字 dict。"""
    out_dir = out_dir or os.environ.get("DEMO_OUT") or os.path.join(HERE, "out")
    os.makedirs(out_dir, exist_ok=True)
    att_path = os.path.join(out_dir, "attribution.jsonl")
    if os.path.exists(att_path):
        os.remove(att_path)
    att = attribution.Attribution(att_path, clock=_Clock())

    u = synthetic.make_universe()
    bars, quotes, prev_closes = u["bars"], u["quotes"], u["prev_closes"]

    print("== demo：全链路（%s）==" % NOTICE)

    # ---- 1) 选池 ----
    rows = pool.liquidity_rows(bars, POOL)
    targets = pool.select_pool(rows, POOL, REB)
    for t in targets:
        att.log("pool-selected", arm="basket", code=t["code"], price=t["price"],
                target_value=round(t["target_value"], 2))
    print("[1/5] 选池：合格 %d 只（价格上限 %.1f，流动性下限 %.0f）"
          % (len(targets), POOL.max_price, POOL.min_median_amount))

    # ---- 2) 再平衡 ----
    positions = {}
    cash = float(RISK.budget)
    state = {"budget_used": {}, "arm_used": {}}
    intents = rebalance.build_intents(positions, targets, quotes, REB, due=True)
    rebalance_fills = 0
    for it in intents:
        ok, why = gate.check(it, state, COST, RISK, REB)
        att.log("intent", arm=it["arm"], code=it["code"], action=it["action"],
                lots=it["lots"], price=it["price"], reason=it["reason"],
                approved=ok, gate_reason=why)
        if not ok:
            continue
        amount = float(it["price"]) * REB.lot_size * int(it["lots"])
        if it["action"] == "open":
            fee = amount * COST.fee_buy
            cash -= amount + fee
            positions[it["code"]] = positions.get(it["code"], 0) + int(it["lots"])
            state["budget_used"]["stock"] = state["budget_used"].get("stock", 0.0) + amount
            state["arm_used"][it["arm"]] = state["arm_used"].get(it["arm"], 0.0) + amount
            side = "buy"
        else:
            fee = amount * COST.fee_sell
            cash += amount - fee
            positions[it["code"]] = positions.get(it["code"], 0) - int(it["lots"])
            side = "sell"
        att.log("fill", arm=it["arm"], code=it["code"], side=side, lots=int(it["lots"]),
                price=it["price"], amount=round(amount, 2), fee=round(fee, 2))
        rebalance_fills += 1
    att.log("rebalance-done", arm="basket", n_intents=len(intents), n_fills=rebalance_fills)
    print("[2/5] 再平衡：%d 条意图，%d 条过闸门并成交" % (len(intents), rebalance_fills))

    # ---- 3) 集合竞价挂单模拟 ----
    pool_codes = [t["code"] for t in targets]
    others = [c for c in u["codes"] if c not in pool_codes]
    candidates = pool_codes[:1] + others[:4]          # 故意包含 1 只与篮子重叠的标的
    bids = auction.build_bids(candidates, prev_closes, quotes, AUC,
                              lot_size=REB.lot_size)
    for b in bids:
        att.log("auction-bid", arm="auction", code=b["code"], price=b["price"],
                lots=b["lots"], prev_close=b["prev_close"])
    lots_before = {b["code"]: int(positions.get(b["code"], 0)) for b in bids}
    lots_after = dict(lots_before)
    market_filled = []
    for b in bids:
        clearing = synthetic.simulate_clearing(b["prev_close"], u["auction_gap"][b["code"]])
        if clearing <= float(b["price"]):
            lots_after[b["code"]] = lots_after.get(b["code"], 0) + int(b["lots"])
            market_filled.append(b["code"])
    fills = auction.settle(bids, lots_before, lots_after, lot_size=REB.lot_size)
    got = sorted(f["code"] for f in fills)
    if got != sorted(market_filled):
        raise RuntimeError("成交判定与模拟市场不一致：%r vs %r" % (got, sorted(market_filled)))
    for f in fills:
        fee = float(f["amount"]) * COST.fee_buy
        cash -= float(f["amount"]) + fee
        positions[f["code"]] = positions.get(f["code"], 0) + int(f["lots"])
        att.log("fill", arm="auction", code=f["code"], side="buy", lots=int(f["lots"]),
                price=f["price"], amount=round(float(f["amount"]), 2), fee=round(fee, 2))
    for b in bids:
        if b["code"] not in market_filled:
            att.log("auction-unfilled", arm="auction", code=b["code"], price=b["price"],
                    lots=b["lots"], detail="出清价高于委托价，未成交")
    print("[3/5] 集合竞价挂单：提交 %d 单，成交 %d 单（成交判定用手数差，含 1 只与篮子重叠的标的）"
          % (len(bids), len(fills)))

    # ---- 4) 归因账本 ----
    lines = att.count()
    print("[4/5] 归因账本：%s 共 %d 行"
          % (os.path.join(os.path.basename(out_dir), "attribution.jsonl"), lines))

    # ---- 5) 报告 ----
    prices = {c: float(q["price"]) for c, q in quotes.items()}
    rep = report.build(att.read(), positions, prices, COST, lot_size=REB.lot_size)
    rep_path = os.path.join(out_dir, "report.md")
    with open(rep_path, "w", encoding="utf-8") as f:
        f.write("> %s。以下数字全部来自合成数据。\n\n" % NOTICE)
        f.write(report.render(rep))
    final_equity = round(cash + float(rep["market_value"]), 2)
    print("[5/5] 报告：%s" % os.path.join(os.path.basename(out_dir), "report.md"))
    print("")
    print("KNOWN pool_size=%d rebalance_fills=%d auction_bids=%d auction_fills=%d "
          "attribution_lines=%d final_equity=%.2f"
          % (len(targets), rebalance_fills, len(bids), len(fills), lines, final_equity))
    return {"pool_size": len(targets), "rebalance_fills": rebalance_fills,
            "auction_bids": len(bids), "auction_fills": len(fills),
            "attribution_lines": lines, "final_equity": final_equity,
            "cash": round(cash, 2), "positions": dict(positions)}


if __name__ == "__main__":
    run()
