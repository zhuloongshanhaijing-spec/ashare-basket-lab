# -*- coding: utf-8 -*-
"""适配器契约：只有两个 typing.Protocol，实现由使用者自己写。

本仓库**不提供**任何具体市场的适配器。核心逻辑只通过这两个协议取数据与下单，
所以换市场 = 写两个类，不需要改核心。
"""
from typing import Mapping, Protocol, Sequence, runtime_checkable


@runtime_checkable
class MarketData(Protocol):
    """行情与账户只读接口。"""

    def quotes(self) -> Mapping[str, Mapping[str, float]]:
        """当前报价：{code: {"price": float, ...}}。"""
        ...

    def daily_bars(self, code: str, lookback: int) -> Sequence[Mapping[str, float]]:
        """最近 lookback 根日线，每根至少含 date / close / volume。"""
        ...

    def positions(self) -> Sequence[Mapping[str, object]]:
        """当前持仓，每条至少含 code / lots。"""
        ...

    def account(self) -> Mapping[str, float]:
        """账户现金等只读字段。"""
        ...


@runtime_checkable
class Broker(Protocol):
    """下单接口。返回值统一为 {"ok": bool, "message": str, ...}。"""

    def buy(self, code: str, price: float, lots: int) -> Mapping[str, object]:
        ...

    def sell(self, code: str, price: float, lots: int) -> Mapping[str, object]:
        ...

    def cancel(self, order_id: str) -> Mapping[str, object]:
        ...
