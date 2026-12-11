# -*- coding: utf-8 -*-
"""下单前闸门：只做判定，不下单。返回 (approved: bool, reason: str)。

设计取向（踩过的坑都写在注释里）：
- **降风险方向无条件放行**：平仓 / 减仓属于降低风险，即使已停手也放行；
- **未知动作 fail-closed**：action 缺失或写错时拒绝，不默认放行；
- **AI 来源的开仓意图一律拒绝**：AI 只允许减仓 / 平仓；
- **未验证的能力不许用于真钱**（例如卖空）；
- **费率门槛**：预期毛收益必须 ≥ 往返全成本 x 安全系数；
- **预算与集中度**：单笔、单标的、单臂三道上限。
"""
import time
from typing import Mapping, Optional, Tuple

from .config import CostConfig, RebalanceConfig, RiskConfig

RISK_REDUCING_ACTIONS = ("close", "trim")


def check(intent: Mapping[str, object], state: Mapping[str, object],
          cost_cfg: CostConfig, risk_cfg: RiskConfig, reb_cfg: RebalanceConfig,
          *, data_epoch: Optional[float] = None, now: Optional[float] = None
          ) -> Tuple[bool, str]:
    action = intent.get("action")
    arm = str(intent.get("arm") or "?")
    market = str(intent.get("market") or "stock")

    if state.get("corrupt"):
        return False, "状态损坏：停一切下单，需人工对账"

    if action in RISK_REDUCING_ACTIONS:
        return True, "平仓/减仓属降风险方向，放行"

    if action != "open":
        return False, "未知动作 %r：只放行 open 与降风险动作 %s" % (
            action, "/".join(RISK_REDUCING_ACTIONS))

    if state.get("reg_halt"):
        return False, "已命中监管类提示：停一切新开仓，等人工复核"
    if state.get("halted"):
        return False, "已永久停手"
    if state.get("halt_new"):
        return False, "回撤或系统异常：停新仓"

    if data_epoch is not None:
        now = time.time() if now is None else float(now)
        age = now - float(data_epoch) if data_epoch else 1e18
        if age > float(risk_cfg.data_stale_seconds):
            return False, "数据陈旧 %.0f 秒（>%.0f 秒）：停新仓" % (age, risk_cfg.data_stale_seconds)

    features = intent.get("features") or {}
    if "ai" in features or "ai_origin" in features:
        return False, "AI 来源意图只允许减仓/平仓，拒绝开仓"

    if intent.get("side") == "short" and not risk_cfg.short_sell_verified:
        return False, "卖空未验证"

    need = cost_cfg.gate_pct
    exp = float(intent.get("expected_gross_pct") or 0.0)
    if exp < need:
        return False, "预期毛收益 %.2f%% < 费率门槛 %.2f%%" % (exp, need)

    price = float((features or {}).get("price") or intent.get("price") or 0.0)
    lots = int(intent.get("lots") or 1)
    order_value = price * int(reb_cfg.lot_size) * lots if market == "stock" else 0.0

    used = float((state.get("budget_used") or {}).get(market, 0.0))
    if used + order_value > float(risk_cfg.budget):
        return False, "预算已用 %.0f/%.0f（本次 %.0f）" % (used, risk_cfg.budget, order_value)

    if order_value > float(risk_cfg.budget) * float(risk_cfg.max_single_pct):
        return False, "单标的 %.0f > 预算 %.0f%%" % (order_value, risk_cfg.max_single_pct * 100)

    arm_cap = float((risk_cfg.arm_caps or {}).get(arm) or 0.0)
    if arm_cap > 0:
        arm_used = float((state.get("arm_used") or {}).get(arm, 0.0))
        if arm_used + order_value > arm_cap:
            return False, "单臂 %s 授信已用 %.0f/%.0f（本次 %.0f）" % (
                arm, arm_used, arm_cap, order_value)

    arm_used = float((state.get("arm_used") or {}).get(arm, 0.0))
    if arm_used + order_value > float(risk_cfg.budget) * float(risk_cfg.max_arm_pct):
        return False, "单臂 %s 已用 %.0f 超预算 %.0f%%" % (
            arm, arm_used, risk_cfg.max_arm_pct * 100)

    return True, "通过"
