# -*- coding: utf-8 -*-
"""JSONL 归因账本：每一笔决策、每一次闸门判定都落盘，事后能回答
「为什么买、为什么卖、为什么没卖」。

一行一条 JSON，字段 = {"ts", "type", ...}。只追加，不改写。
"""
import json
import os
import time
from typing import Callable, Dict, List, Optional


class Attribution:
    def __init__(self, path: str, clock: Optional[Callable[[], str]] = None):
        self.path = path
        self._clock = clock or (lambda: time.strftime("%Y-%m-%d %H:%M:%S"))
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)

    def log(self, type: str, **fields) -> Dict[str, object]:
        rec: Dict[str, object] = {"ts": self._clock(), "type": type}
        rec.update(fields)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
        return rec

    def read(self) -> List[Dict[str, object]]:
        if not os.path.exists(self.path):
            return []
        out: List[Dict[str, object]] = []
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    def count(self) -> int:
        return len(self.read())
