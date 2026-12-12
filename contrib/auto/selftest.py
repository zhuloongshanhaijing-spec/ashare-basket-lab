# -*- coding: utf-8 -*-
"""内置自测：python3 -m contrib.auto --selftest

全部离线、全部用合成数据（非真实行情、非真实账户），不写 out/ 以外的任何地方，
不联网，不起子进程。每一项失败都会打印出来。
"""
import ast
import datetime
import json
import os
import sys
import tempfile

from contrib.auto import cli, pipeline, submit
from contrib.auto.contract import validate_payload
from contrib.auto.redact import scan_payload

NL = chr(10)
HERE = os.path.dirname(os.path.abspath(__file__))
# 合成数据，非真实行情。假值故意「拼出来」：源码里不出现完整的邮箱 / 手机号 / 账号 /
# 绝对路径字面量，本仓库自己的机械闸门就不会把测试夹具当成真的 PII（运行时一模一样）。
FAKE_PSEUDONYM = "c-0123abcd4567"
FAKE_EMAIL = "someone" + chr(64) + "example.com"
FAKE_PHONE = "138" + "0013" + "8000"
FAKE_ACCOUNT = "8888" + "8888"
FAKE_LONG_DIGITS = "123" + "456" + "789"
FAKE_BAD_CODE = "1234" + "5678"
FAKE_URL = "https:" + "//example.com/x"
FAKE_PATH = "/" + "Users" + "/someone/x"
NETWORK_MODULES = ("socket", "urllib", "requests", "http", "ftplib", "smtplib")
PROCESS_MODULES = ("subprocess", "webbrowser")
STDLIB_OK = ("argparse", "ast", "csv", "datetime", "hashlib", "json", "os", "re",
             "subprocess", "sys", "tempfile", "webbrowser")


class FakeAdapter:
    """合成数据，非真实行情：把一串写死的记录当成账户导出。"""

    name = "fake"
    qty_unit = "shares"
    lot_size = 100
    venue = "sim"

    def __init__(self, orders, equity=()):
        self._orders = list(orders)
        self._equity = list(equity)

    def config(self):
        return {"pool_size": 50, "rebalance_days": 7, "note": "我的备注里有名字 张三"}

    def orders(self, since, until):
        for record in self._orders:
            yield record

    def equity(self, since, until):
        for record in self._equity:
            yield record


def _orders():
    return [
        {"ts": "2026-12-01 09:30:00", "code": "600000", "side": "buy", "qty": 1000,
         "price": 10.0, "filled_qty": 1000, "avg_price": 10.02, "status": "filled",
         "order_type": "auction", "fee": 5.0, "ref_price": 10.0, "strategy": "rebalance",
         "account": FAKE_ACCOUNT, "name": "张三", "phone": FAKE_PHONE},
        {"ts": "2026-12-01 10:05:00", "code": "600001", "side": "sell", "qty": 2000,
         "price": 20.0, "filled_qty": 0, "status": "rejected",
         "reason": "contact me at " + FAKE_EMAIL, "order_type": "limit", "fee": 0.0},
        {"ts": "2026-12-02 14:00:00", "code": "600002", "side": "buy", "qty": 500,
         "price": 8.0, "filled_qty": 200, "avg_price": 7.98, "status": "cancelled",
         "ref_price": 8.0, "fee": 1.0},
        {"ts": "2026-12-02 14:30:00", "code": FAKE_BAD_CODE, "side": "buy", "qty": 100,
         "price": 5.0, "filled_qty": 100, "avg_price": 5.0, "status": "filled"},
        {"ts": "2026-12-03 09:30:00", "code": "600003", "side": "sell", "qty": 300,
         "price": 12.0, "filled_qty": 300, "avg_price": 12.1, "status": "filled",
         "ref_price": 12.0, "fee": 2.0},
    ]


def _equity():
    return [
        {"date": "2026-12-01", "nav": 1000.0},
        {"date": "2026-12-02", "nav": 990.0},
        {"date": "2026-12-03", "nav": 1010.0},
    ]


def _build(orders=None, equity=None, **kwargs):
    options = {"pseudonym": FAKE_PSEUDONYM, "since": "2026-12-01", "until": "2026-12-03",
               "venue": "sim", "qty_unit": "shares", "lot_size": 100, "config": None,
               "with_orders": True, "max_chars": pipeline.DEFAULT_MAX_CHARS,
               "generated_at": "2026-12-11T12:00:00+0800"}
    options.update(kwargs)
    return pipeline.build_payload(
        _orders() if orders is None else orders,
        _equity() if equity is None else equity, **options)


def _imports(path):
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
        elif isinstance(node, ast.Attribute) and node.attr in ("system", "popen"):
            names.add("os." + node.attr)
    return names


def check_whitelist():
    payload, local = _build()
    text = pipeline.render(payload)
    leaked = [x for x in (FAKE_ACCOUNT, "张三", FAKE_PHONE, FAKE_EMAIL) if x in text]
    return ("白名单：账号/姓名/手机/邮箱一个都不进载荷",
            not leaked and local["counters"].get("extra_fields") == 1,
            "泄漏：%s" % leaked if leaked else "计数 %s" % local["counters"])


def check_bad_code_and_text():
    payload, local = _build()
    counters = local["counters"]
    ok = (counters.get("bad_code") == 1 and counters.get("bad_reason") == 1
          and payload["orders"]["total"] == 4)
    return ("坏代码整条丢、脏原因降级", ok, str(counters))


def check_status_and_units():
    payload, _local = _build(qty_unit="lots")
    events = {e["code"]: e for e in payload["order_events"]}
    partial = events["600002"]
    lots_ok = events["600000"]["qty"] == 1000 * 100
    ok = (partial["status"] == "partial" and partial["filled_qty"] == 200 * 100
          and lots_ok and payload["unit"]["declared_by_adapter"] == "lots")
    return ("状态由成交量决定、单位 lots 转成股", ok,
            "600002=%s/%s 600000.qty=%s" % (partial["status"], partial["filled_qty"],
                                           events["600000"]["qty"]))


def check_rates():
    payload, _local = _build()
    orders = payload["orders"]
    # 4 条计入：600000 全成、600001 拒、600002 部成、600003 全成
    ok = (orders["total"] == 4 and orders["filled_orders"] == 3
          and abs(orders["fill_rate"] - 0.75) < 1e-9
          and orders["ordered_shares"] == 3800 and orders["filled_shares"] == 1500
          and abs(orders["share_fill_rate"] - 1500 / 3800) < 1e-4
          and orders["by_status"]["rejected"] == 1 and orders["by_status"]["partial"] == 1)
    return ("成交率与分桶算术", ok,
            "fill_rate=%s share=%s" % (orders["fill_rate"], orders["share_fill_rate"]))


def check_slippage():
    payload, _local = _build()
    slip = payload["orders"]["slippage_bps"]
    # 600000 买 10.02/10.00 = +20bps；600002 买 7.98/8.00 = -25bps；600003 卖 12.10/12.00 = -83.33bps
    ok = (slip is not None and slip["n"] == 3 and abs(slip["median"] - (-25.0)) < 0.01)
    return ("相对参考价的偏离（中位）", ok, str(slip))


def check_equity():
    payload, _local = _build()
    block = payload["equity"]
    # 1.0 -> 0.99 -> 1.01：最大回撤 1%
    ok = (block["days"] == 3 and block["start_nav"] == 1.0
          and abs(block["end_nav"] - 1.01) < 1e-9 and abs(block["max_dd_pct"] - 1.0) < 1e-6
          and payload["daily"][0]["nav"] == 1.0)
    return ("净值归一化与最大回撤", ok, str(block))


def check_batch_id():
    first, _a = _build()
    again, _b = _build()
    more, _c = _build(_orders() + [{"ts": "2026-12-03 15:00:00", "code": "600004",
                                   "side": "buy", "qty": 100, "price": 3.0,
                                   "filled_qty": 100, "avg_price": 3.0, "status": "filled"}])
    ok = (first["batch_id"] == again["batch_id"] and first["batch_id"] != more["batch_id"]
          and len(first["batch_id"]) == 16)
    return ("批次号稳定且对内容敏感", ok, "%s / %s" % (first["batch_id"], more["batch_id"]))


def check_validate():
    payload, _local = _build()
    clean = validate_payload(payload)
    tampered = json.loads(pipeline.render(payload))
    tampered["orders"]["by_status"]["filled"] = -1
    tampered["order_events"][0]["code"] = FAKE_BAD_CODE
    tampered["extra_key"] = 1
    dirty = validate_payload(tampered)
    ok = (clean == [] and len(dirty) >= 1)
    return ("载荷自校验通过、篡改被拒", ok, "clean=%s dirty=%s" % (clean, dirty[:2]))


def check_redaction():
    crafted = {"a": FAKE_EMAIL, "b": FAKE_PHONE, "c": FAKE_LONG_DIGITS,
               "d": FAKE_URL, "e": FAKE_PATH,
               "f": "A" * 40, "g": "ok", "h": 123456}
    rules = sorted({rule for rule, _path in scan_payload(crafted)})
    ok = rules == sorted(["email", "phone", "long_digits", "url", "abs_path", "long_token"])
    return ("出门检查：六类规则都能命中，数字字段不误报", ok, str(rules))


def check_size_cap():
    orders = []
    for index in range(3000):
        orders.append({"ts": "2026-12-01 09:30:00", "code": "600000", "side": "buy",
                       "qty": 100, "price": 10.0, "filled_qty": 100, "avg_price": 10.0,
                       "status": "filled"})
    payload, local = _build(orders, [], with_orders=True, max_chars=20000)
    size = len(pipeline.render(payload))
    ok = (payload["order_events_truncated"] is True and size <= 20000
          and payload["order_events_total"] == 3000
          and 0 < len(payload["order_events"]) < 3000)
    return ("超长载荷截断到上限以内", ok,
            "%d 字符，带 %d/%d 条" % (size, len(payload["order_events"]), 3000))


def check_static_imports():
    offline = ["contract.py", "pipeline.py", "redact.py", "cli.py", "__main__.py",
               os.path.join("adapters", "csv_dir.py"), "selftest.py"]
    problems = []
    for name in offline:
        names = _imports(os.path.join(HERE, name))
        bad = [n for n in names if n in NETWORK_MODULES or n in PROCESS_MODULES
               or n.startswith("os.")]
        extra = [n for n in names if n not in STDLIB_OK and n != "contrib"]
        if bad or extra:
            problems.append("%s: %s%s" % (name, bad, extra))
    names = _imports(os.path.join(HERE, "submit.py"))
    bad = [n for n in names if n in NETWORK_MODULES or n.startswith("os.")]
    if bad:
        problems.append("submit.py: %s" % bad)
    return ("静态检查：离线模块不 import 网络/子进程，submit 只用 gh 与浏览器",
            not problems, "；".join(problems) if problems else "通过")


def check_submit_dry_run():
    real = submit.subprocess

    class Boom(object):
        def run(self, *args, **kwargs):
            raise AssertionError("DRY-RUN 不应该起进程")

    submit.subprocess = Boom()
    try:
        ok, message = submit.create_issue_gh("owner/name", "contribution: x", "out/x.md",
                                            dry_run=True)
    finally:
        submit.subprocess = real
    good = (ok and message.startswith("DRY-RUN") and "--body-file" in message
            and "--body " not in message and "token" not in message.lower())
    return ("提交 DRY-RUN 不起进程、正文走文件不带 token", good, message[:80])


def check_adapter_file():
    folder = tempfile.mkdtemp(prefix="contrib-auto-selftest-")
    path = os.path.join(folder, "my_adapter.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(NL.join([
            "class Adapter:",
            "    name = \"mine\"",
            "    qty_unit = \"lots\"",
            "    lot_size = 100",
            "    venue = \"sim\"",
            "    def orders(self, since, until):",
            "        yield {\"ts\": \"2026-12-01\", \"code\": \"600000\", \"side\": \"buy\",",
            "               \"qty\": 2, \"price\": 10.0, \"filled_qty\": 2,",
            "               \"avg_price\": 10.0, \"status\": \"filled\"}",
        ]) + NL)
    adapter = cli.load_adapter(path, [])
    raw = list(adapter.orders(datetime.date(2026, 12, 1), datetime.date(2026, 12, 1)))
    payload, local = pipeline.build_payload(
        raw, [], pseudonym=FAKE_PSEUDONYM, since="2026-12-01", until="2026-12-01",
        venue=adapter.venue, qty_unit=adapter.qty_unit, lot_size=adapter.lot_size,
        config=None, with_orders=True, max_chars=pipeline.DEFAULT_MAX_CHARS,
        generated_at="2026-12-11T12:00:00+0800")
    ok = (local["orders_kept"] == 1 and payload["order_events"][0]["qty"] == 200
          and validate_payload(payload) == [])
    return ("适配器文件能被加载并产出合规载荷", ok,
            "kept=%d qty=%s" % (local["orders_kept"], payload["order_events"][0]["qty"]))


def check_csv_dir():
    folder = tempfile.mkdtemp(prefix="contrib-auto-csv-")
    with open(os.path.join(folder, "orders.csv"), "w", encoding="utf-8") as handle:
        handle.write(NL.join([
            "委托时间,代码,方向,委托数量,委托价,成交数量,成交均价,状态,费用,参考价,账号,姓名",
            "2026-12-01 09:30:00,600000,买入,1000,10.0,1000,10.02,全部成交,5.0,10.0," + FAKE_ACCOUNT + ",张三",
            "2026-12-01 10:05:00,600001,卖出,2000,20.0,0,,废单,0,20.0," + FAKE_ACCOUNT + ",张三",
            "2026-12-05 10:05:00,600002,买入,100,3.0,100,3.0,全部成交,1.0,3.0," + FAKE_ACCOUNT + ",张三",
        ]) + NL)
    with open(os.path.join(folder, "equity.csv"), "w", encoding="utf-8") as handle:
        handle.write(NL.join(["日期,净值", "2026-12-01,1000", "2026-12-02,990"]) + NL)
    adapter = cli.load_adapter(os.path.join(HERE, "adapters", "csv_dir.py"),
                              ["dir=" + folder])
    raw_orders, raw_equity = pipeline.collect(
        adapter, datetime.date(2026, 12, 1), datetime.date(2026, 12, 3))
    payload, local = pipeline.build_payload(
        raw_orders, raw_equity, pseudonym=FAKE_PSEUDONYM, since="2026-12-01",
        until="2026-12-03", venue=adapter.venue, qty_unit=adapter.qty_unit,
        lot_size=adapter.lot_size, config=None, with_orders=True,
        max_chars=pipeline.DEFAULT_MAX_CHARS, generated_at="2026-12-11T12:00:00+0800")
    text = pipeline.render(payload)
    ok = (local["orders_kept"] == 2 and payload["orders"]["by_status"]["rejected"] == 1
          and payload["orders"]["unfilled_reasons"].get("unknown") == 1
          and local["equity_points"] == 2 and FAKE_ACCOUNT not in text and "张三" not in text
          and adapter.sensitive_columns_skipped == 2 and validate_payload(payload) == [])
    return ("参考适配器：窗口过滤、状态映射、敏感列不读", ok,
            "kept=%d 敏感列=%d" % (local["orders_kept"], adapter.sensitive_columns_skipped))


def check_empty_window():
    payload, local = _build([], [])
    ok = (local["orders_kept"] == 0 and local["equity_points"] == 0
          and payload["orders"]["total"] == 0 and validate_payload(payload) == [])
    return ("空窗口不产生脏载荷（cli 会直接拒绝提交）", ok, str(local["counters"]))


CHECKS = (check_whitelist, check_bad_code_and_text, check_status_and_units, check_rates,
          check_slippage, check_equity, check_batch_id, check_validate, check_redaction,
          check_size_cap, check_static_imports, check_submit_dry_run, check_adapter_file,
          check_csv_dir, check_empty_window)


def main():
    failed = 0
    for check in CHECKS:
        try:
            name, ok, detail = check()
        except Exception as exc:
            name, ok, detail = check.__name__, False, "%s: %s" % (type(exc).__name__, exc)
        if not ok:
            failed += 1
        print("%s %s —— %s" % ("PASS" if ok else "FAIL", name, detail))
    print("自测%s：%d 项，失败 %d 项" % ("通过" if not failed else "未通过", len(CHECKS), failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
