# -*- coding: utf-8 -*-
"""与平台无关的核心：选池 / 再平衡 / 成本闸门 / 集合竞价挂单 / JSONL 归因 / 报告。

约束（改动前先读）：
- 只用 Python 标准库，零第三方依赖；
- 不联网、不下单、不读任何账户凭据；
- **不包含任何交易平台 / 券商的对接代码**（HTTP、cookie、签名、endpoint 一律没有）。
  要接自己的市场，请自己实现 `core.protocol.Broker` 与 `core.protocol.MarketData`。
"""
__version__ = "0.1.0-experimental"
