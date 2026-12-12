# -*- coding: utf-8 -*-
"""命令行入口：在仓库根目录跑

    python3 -m contrib.auto --adapter 你的适配器.py --submit gh

默认什么都不提交：只在 out/ 里写一份载荷文件给你看。提交要自己加 --submit。
"""
import argparse
import datetime
import json
import os
import sys

from contrib.auto import pipeline
from contrib.auto.contract import clean_config, validate_payload
from contrib.auto.redact import scan_payload
from contrib.auto.submit import (DEFAULT_LABEL, DEFAULT_REPO, create_issue_gh, gh_ready,
                                 issue_body, issue_title, open_issue_url)
from contrib.export_trades import check_path

NL = chr(10)
DQ = chr(34)
HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE = os.path.join(os.path.dirname(HERE), "pool_baseline.json")
DEFAULT_STATE = ".contrib_state"
DEFAULT_OUT = "out"
DEFAULT_WINDOW_DAYS = 30


class CliError(Exception):
    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


def _parse_day(text):
    try:
        return datetime.date.fromisoformat(str(text).strip())
    except ValueError:
        raise CliError(2, "日期要写成 YYYY-MM-DD：" + str(text)[:24])


def _quote_arg(text):
    return DQ + text + DQ if (" " in text or DQ in text) else text


def load_adapter(path, pairs):
    """把你的适配器文件当模块执行，取出 Adapter 类并实例化。"""
    why = check_path(path)
    if why:
        raise CliError(2, "拒绝执行：" + why)
    if not os.path.isfile(path):
        raise CliError(1, "找不到适配器文件：" + os.path.basename(path))
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    namespace = {"__name__": "contrib_adapter", "__file__": os.path.abspath(path)}
    try:
        exec(compile(source, os.path.basename(path), "exec"), namespace)
    except Exception as exc:
        raise CliError(1, "适配器文件跑不起来：%s: %s" % (type(exc).__name__, str(exc)[:120]))
    cls = namespace.get("Adapter")
    if not isinstance(cls, type):
        raise CliError(2, "适配器文件里没有 Adapter 类")
    kwargs = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise CliError(2, "--adapter-arg 要写成 k=v：" + str(pair)[:40])
        key, _sep, value = pair.partition("=")
        kwargs[key.strip()] = value
    try:
        return cls(**kwargs)
    except TypeError as exc:
        raise CliError(2, "适配器不接受这些参数：" + str(exc)[:120])


def load_state(state_dir):
    """本地状态：随机假名 + 上次提交到哪一天。假名是随机数，和你的账号无关。"""
    path = os.path.join(state_dir, "state.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as handle:
                state = json.load(handle)
        except (OSError, ValueError):
            state = None
        if isinstance(state, dict) and isinstance(state.get("pseudonym"), str) and state["pseudonym"]:
            state.setdefault("batches", [])
            return state, path
    return {"pseudonym": "c-" + os.urandom(6).hex(), "last_until": None, "batches": []}, path


def save_state(path, state):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + NL)


def resolve_window(args, state):
    today = datetime.date.today()
    until = _parse_day(args.until) if args.until else today
    if args.since:
        since = _parse_day(args.since)
    elif state.get("last_until"):
        since = _parse_day(state["last_until"]) + datetime.timedelta(days=1)
    else:
        since = until - datetime.timedelta(days=DEFAULT_WINDOW_DAYS)
    if since > until:
        raise CliError(2, "窗口是空的：since 晚于 until（上次已经交到 %s）" % state.get("last_until"))
    return since, until


def _baseline_note(payload):
    try:
        with open(BASELINE, encoding="utf-8") as handle:
            base = json.load(handle)
    except (OSError, ValueError):
        return ""
    count = base.get("contributors")
    if not isinstance(count, int) or count <= 0:
        return "池内还没有别人的统计（contrib/pool_baseline.json 里 contributors = 0）；你的这份会是第一份。"
    median = base.get("fill_rate_median")
    mine = payload["orders"]["fill_rate"]
    if not isinstance(median, (int, float)):
        return "池内已有 %d 位贡献者。" % count
    return ("池内 %d 位贡献者的成交率中位数 %.1f%%，你的是 %.1f%%。"
            % (count, median * 100.0, mine * 100.0))


def schedule_text(argv):
    command = "python3 -m contrib.auto " + " ".join(_quote_arg(a) for a in argv)
    lines = [
        "把下面任意一条加到**你自己的**定时任务里（我们不替你装，也不碰你的机器）：",
        "",
        "Linux / macOS（cron，交易日 18:17 跑一次；<仓库路径> 换成仓库的绝对路径）：",
        "    17 18 * * 1-5 cd <仓库路径> && " + command + " >> out/contrib-auto.log 2>&1",
        "",
        "macOS（launchd，plist 里的两处 <...> 自己替换）：",
        "    <key>ProgramArguments</key>",
        "    <array>",
        "      <string>/usr/bin/python3</string>",
        "      <string>-m</string>",
        "      <string>contrib.auto</string>",
        "    </array>",
        "    <key>WorkingDirectory</key><string><仓库路径></string>",
        "    <key>StartCalendarInterval</key><dict><key>Hour</key><integer>18</integer>"
        "<key>Minute</key><integer>17</integer></dict>",
        "",
        "Windows（任务计划程序，命令行）：",
        "    schtasks /Create /SC DAILY /TN contrib-auto /ST 18:17 "
        "/TR " + DQ + "cmd /c cd <仓库路径> && " + command + DQ,
        "",
        "定时任务里不要放任何凭据：gh 用它自己的登录，适配器读它自己的配置。",
    ]
    return NL.join(lines)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m contrib.auto",
        description="把你自己账户的委托与净值整理成一份可提交的载荷（默认不提交）")
    parser.add_argument("--adapter", help="你的适配器文件（里面有一个 Adapter 类）")
    parser.add_argument("--adapter-arg", action="append", metavar="K=V",
                        help="传给 Adapter 构造函数的参数，可重复")
    parser.add_argument("--since", help="窗口起（含），YYYY-MM-DD")
    parser.add_argument("--until", help="窗口止（含），YYYY-MM-DD，默认今天")
    parser.add_argument("--venue", help="覆盖适配器声明的场所标签（小写短标识）")
    parser.add_argument("--qty-unit", choices=("shares", "lots"),
                        help="覆盖适配器声明的数量单位")
    parser.add_argument("--lot-size", type=int, help="覆盖适配器声明的每手股数")
    parser.add_argument("--with-orders", action="store_true",
                        help="载荷里附逐笔委托（会公开代码、价格、时间）；默认只交汇总")
    parser.add_argument("--submit", choices=("none", "gh", "url", "file"), default="none",
                        help="怎么交：none 只写文件（默认）/ gh 自动开 issue / url 预填链接 / file 手贴")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="目标仓库 owner/name")
    parser.add_argument("--label", default=DEFAULT_LABEL,
                        help="issue 标签（没有会自动退回不加标签）")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出目录（默认 out）")
    parser.add_argument("--state", default=DEFAULT_STATE, help="本地状态目录（默认 .contrib_state）")
    parser.add_argument("--max-chars", type=int, default=pipeline.DEFAULT_MAX_CHARS,
                        help="载荷字符上限（默认 58000）")
    parser.add_argument("--dry-run", action="store_true", help="只算不写不交，也不联网")
    parser.add_argument("--print-schedule", action="store_true", help="打印定时任务写法后退出")
    parser.add_argument("--selftest", action="store_true", help="跑内置自测后退出")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    try:
        return _run(args, argv)
    except CliError as exc:
        sys.stderr.write(exc.message + NL)
        return exc.code
    except pipeline.PipelineError as exc:
        sys.stderr.write("拒绝继续：" + str(exc) + NL)
        return 4


def _run(args, argv):
    if args.selftest:
        from contrib.auto import selftest
        return selftest.main()
    if args.print_schedule:
        rest = [a for a in argv if a != "--print-schedule"]
        print(schedule_text(rest))
        return 0
    if not args.adapter:
        raise CliError(2, "缺少 --adapter（写一个适配器文件，或者加 --selftest / --print-schedule）")
    for path in (args.out, args.state):
        why = check_path(path)
        if why:
            raise CliError(2, "拒绝执行：" + why)
    if args.lot_size is not None and args.lot_size < 1:
        raise CliError(2, "--lot-size 必须是正整数")

    adapter = load_adapter(args.adapter, args.adapter_arg)
    qty_unit = args.qty_unit or str(getattr(adapter, "qty_unit", "shares")).strip().lower()
    if qty_unit not in ("shares", "lots"):
        raise CliError(2, "适配器声明的 qty_unit 必须是 shares 或 lots")
    lot_size = args.lot_size or int(getattr(adapter, "lot_size", 100) or 100)
    venue = (args.venue or str(getattr(adapter, "venue", "unknown"))).strip().lower()
    clean_venue, _dropped = clean_config({"venue": venue})
    if "venue" not in clean_venue:
        raise CliError(2, "场所标签只能是小写字母、数字、下划线、点、减号（最多 24 个字符）")
    config_fn = getattr(adapter, "config", None)

    state, state_path = load_state(args.state)
    since, until = resolve_window(args, state)
    raw_orders, raw_equity = pipeline.collect(adapter, since, until)
    payload, local = pipeline.build_payload(
        raw_orders, raw_equity,
        pseudonym=state["pseudonym"], since=since.isoformat(), until=until.isoformat(),
        venue=venue, qty_unit=qty_unit, lot_size=lot_size,
        config=config_fn() if callable(config_fn) else None,
        with_orders=args.with_orders, max_chars=args.max_chars,
        generated_at=datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"))

    if not local["orders_kept"] and not local["equity_points"]:
        raise CliError(2, "窗口 %s ~ %s 里没有计入任何委托或净值，没有可交的东西"
                       % (since.isoformat(), until.isoformat()))

    hits = scan_payload(payload, own_ids=(payload["batch_id"], payload["pseudonym"]))
    if hits:
        sys.stderr.write("载荷里有 %d 处看起来像身份、凭据或路径的内容，拒绝写出也不提交：%s"
                         % (len(hits), "；".join("%s @ %s" % hit for hit in hits[:6])) + NL)
        return 3
    problems = validate_payload(payload)
    if problems:
        sys.stderr.write("内部自检没过（这是我们的 bug，不是你的数据）：" + problems[0] + NL)
        return 1

    payload_text = pipeline.render(payload)
    body = issue_body(payload_text, payload["batch_id"])
    title = issue_title(payload["batch_id"])
    out_json = os.path.join(args.out, "contribution-" + payload["batch_id"] + ".json")
    out_body = os.path.join(args.out, "issue-" + payload["batch_id"] + ".md")

    print("窗口 %s ~ %s" % (since.isoformat(), until.isoformat()))
    print("读入委托 %d 条，计入 %d 条；净值 %d 点"
          % (local["orders_seen"], local["orders_kept"], local["equity_points"]))
    if local["counters"]:
        print("丢弃/降级：" + "、".join("%s %d" % (k, local["counters"][k])
                                       for k in sorted(local["counters"])))
    skipped = getattr(adapter, "sensitive_columns_skipped", None)
    if isinstance(skipped, int) and not isinstance(skipped, bool) and skipped > 0:
        print("适配器报告：导出里有 %d 个敏感列，没有读它们" % skipped)
    orders = local["orders"]
    print("成交率 %.1f%%（按笔）/ %.1f%%（按股）；成交金额 %.2f，费用 %.2f"
          % (orders["fill_rate"] * 100.0, orders["share_fill_rate"] * 100.0,
             orders["filled_notional"], orders["fee_total"]))
    if orders["slippage_bps"]:
        slip = orders["slippage_bps"]
        print("相对参考价的偏离：中位 %+.2f bps，P90 %+.2f bps（n=%d，正数 = 买贵了/卖便宜了）"
              % (slip["median"], slip["p90"], slip["n"]))
    if local["equity"]:
        print("归一化净值：%d 天，期末 %.4f，最大回撤 %.2f%%"
              % (local["equity"]["days"], local["equity"]["end_nav"],
                 local["equity"]["max_dd_pct"]))
    if args.with_orders:
        print("逐笔委托：带 %d 条 / 共 %d 条%s"
              % (local["events_included"], local["events_total"],
                 "（超长被截断，只带最近的）" if payload.get("order_events_truncated") else ""))
    note = _baseline_note(payload)
    if note:
        print(note)
    print("载荷 %d 字符" % len(payload_text))

    if args.dry_run:
        print("DRY-RUN：没有写文件、没有提交、没有联网。")
        print("真跑会写：%s" % out_json)
        if args.submit == "gh":
            print(create_issue_gh(args.repo, title, out_body, args.label, dry_run=True)[1])
        return 0

    os.makedirs(args.out, exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + NL)
    print("载荷文件：%s（提交前请自己打开看一遍）" % out_json)
    # 假名第一次跑就落盘：否则每次跑都是新假名，维护者没法判断窗口是否重叠。
    # last_until 只在载荷真的交出去之后才推进（下面 gh / url 分支里）。
    save_state(state_path, state)

    if args.submit == "none":
        print("没有提交任何东西。要交就加 --submit gh（自动开 issue）或 --submit url（预填链接）。")
        return 0
    with open(out_body, "w", encoding="utf-8") as handle:
        handle.write(body)
    if args.submit == "file":
        print("issue 正文：%s —— 自己开一个 issue 把它贴进去。" % out_body)
        print("窗口没有自动推进：下次还从 %s 开始，想跳过就删掉 %s 或加 --since。"
              % (state.get("last_until") or "默认起点", state_path))
        return 0
    if args.submit == "url":
        ok, message = open_issue_url(args.repo, title, body)
        print(message)
        if not ok:
            return 5
        state["last_until"] = until.isoformat()
        state["batches"] = (state.get("batches") or [])[-19:] + [payload["batch_id"]]
        save_state(state_path, state)
        print("窗口已推进到 %s；如果最后没点提交，删掉 %s 就能重来。" % (until.isoformat(), state_path))
        return 0

    if not gh_ready():
        sys.stderr.write("没找到能用的 gh。装好并登录（gh auth login）后重试，"
                         "或者改用 --submit url。" + NL)
        return 5
    ok, message = create_issue_gh(args.repo, title, out_body, args.label)
    print(message)
    if not ok:
        return 5
    state["last_until"] = until.isoformat()
    state["batches"] = (state.get("batches") or [])[-19:] + [payload["batch_id"]]
    save_state(state_path, state)
    print("窗口已推进到 %s；下次自动从 %s 之后开始。" % (until.isoformat(), until.isoformat()))
    return 0
