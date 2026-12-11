# -*- coding: utf-8 -*-
"""参数与版本开关。

⚠️ 这里的数字是**通用示例默认值**，不是任何人的账户配置。使用前必须按
自己的市场（费率、最小交易单位、流动性）和自己的资金改。口径说明见
`docs/METHOD.md`。

版本开关：`CORE_PROFILE` 环境变量。两个版本共用同一套代码，差别只在配置，
不 fork 代码。
  - `experimental`（默认）：本仓库当前唯一可用的版本，**可能亏钱**。
  - `stable`：尚未发布。请求它会直接报错，避免有人误以为存在稳定版。
"""
import os
from dataclasses import dataclass, field
from typing import Mapping, Tuple

PROFILE = os.environ.get("CORE_PROFILE", "experimental")
if PROFILE != "experimental":
    raise RuntimeError(
        "profile %r 不可用：本仓库只发布 experimental（实验版）。"
        "稳定版尚未存在，请勿假设它存在。" % PROFILE
    )


@dataclass(frozen=True)
class PoolConfig:
    """选池：流动性前 N 只 ∩ 股价 ≤ max_price ∩ 成交额中位 ≥ 下限。"""

    top_n: int = 50
    max_price: float = 30.0
    min_median_amount: float = 500_000.0
    lookback: int = 60
    min_bars: int = 20


@dataclass(frozen=True)
class RebalanceConfig:
    """等权再平衡：目标总市值、买卖阈值、周期。"""

    period_days: int = 7
    sell_ratio: float = 1.6      # 持仓市值 > 目标 x 1.6 才卖
    buy_ratio: float = 0.7       # 持仓市值 < 目标 x 0.7 才买
    drift_low_ratio: float = 0.4  # 低于目标 x 0.4 视为漂移（只卖不买）
    target_total: float = 1_000_000.0
    lot_size: int = 100
    expected_gross_pct: float = 2.0  # 单次建仓的预期毛收益，用于过费率门槛


@dataclass(frozen=True)
class CostConfig:
    """成本口径：费率门槛 = 往返全成本 x 安全系数。"""

    fee_buy: float = 0.001556
    fee_sell: float = 0.002608
    round_trip_cost: float = 0.00509
    fee_safety: float = 1.5

    @property
    def gate_pct(self) -> float:
        return self.round_trip_cost * self.fee_safety * 100.0


@dataclass(frozen=True)
class RiskConfig:
    """预算与集中度。"""

    budget: float = 1_000_000.0
    max_single_pct: float = 0.05
    max_arm_pct: float = 0.40
    arm_caps: Mapping[str, float] = field(default_factory=dict)
    data_stale_seconds: float = 300.0
    short_sell_verified: bool = False
    halt_keywords: Tuple[str, ...] = ()  # 使用者按自己市场的规则填；留空 = 不做关键词熔断


@dataclass(frozen=True)
class AuctionConfig:
    """开盘集合竞价限价买单。"""

    bid_ratio: float = 0.98
    lots_per_order: int = 2
    max_orders_per_window: int = 16
    committed_cap: float = 100_000.0
    max_price: float = 135.0
    quote_crosscheck: float = 0.02


POOL = PoolConfig()
REBALANCE = RebalanceConfig()
COST = CostConfig()
RISK = RiskConfig()
AUCTION = AuctionConfig()
