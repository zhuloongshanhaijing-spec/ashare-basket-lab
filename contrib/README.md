# 贡献你的成交记录（自愿 · 零服务器）

> **先说清楚：提交就是公开。**
> 载荷通过**公开的 issue** 交给我们，所以里面的每一行任何人都能看到，还会带上你的 GitHub 账号。
> 文件里没有身份列，但**算不上匿名**。

## 两条路，选一条

| 你愿意公开什么 | 跑什么 | 交什么 |
|---|---|---|
| **什么都不公开** | 什么都不用跑 | 什么都不用交 |
| 汇总数字：成交率、成交价偏离、归一化净值 | `python3 -m contrib.auto --adapter 你的适配器.py --submit gh` | 一份 `contribution-<批次号>.json` |
| 汇总 + 逐笔委托（代码、价格、时间） | 同上，加 `--with-orders` | 同上，多一段逐笔 |
| 只有六列成交明细（老办法，不用写代码） | `python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl` | `trades.jsonl` 或 `summary.json` |

老办法的字段与自查命令见 [SCHEMA.md](SCHEMA.md)；自动路的载荷字段见 [SCHEMA-AUTO.md](SCHEMA-AUTO.md)。
**两条路都不交，完全不影响你使用本仓库的全部功能。** 我们没有服务器：不跑任何联网采集器，
不做遥测，不接收任何推送 —— 我们不知道你有没有运行过它。

## 自动路：三步，之后不用再管

### 1. 写一个适配器（三十行以内）

适配器就是**你自己的一个 Python 文件**，告诉我们怎么从你的账户拿到委托和净值。
参考实现在 [auto/adapters/csv_dir.py](auto/adapters/csv_dir.py)
（读一个目录里的 CSV / JSONL 导出），骨架长这样：

```python
class Adapter:
    name = "my-account"
    qty_unit = "shares"      # 数量单位：shares（股）或 lots（手）
    lot_size = 100           # 1 手 = 多少股
    venue = "sim"            # 公开的场所标签，随便起，别写你的账号

    def config(self):        # 可选：你跑的策略参数（会公开）
        return {"pool_size": 50, "rebalance_days": 7}

    def orders(self, since, until):        # 必填：逐条产出委托记录
        for row in my_own_data_source():   # ← 你自己的数据来源
            if not since <= row.date <= until:
                continue
            yield {"ts": row.time, "code": row.code, "side": row.side,
                   "qty": row.qty, "price": row.price,
                   "filled_qty": row.filled_qty, "avg_price": row.avg_price,
                   "status": row.status, "fee": row.fee, "ref_price": row.ref_price}

    def equity(self, since, until):        # 可选：逐条产出每日净值
        for row in my_own_nav():
            yield {"date": row.date, "nav": row.nav}
```

- **本仓库不提供任何平台的对接代码，也不提供对接说明。** 怎么从你自己的账户拿到数据，
  是你自己的事：你自己写的代码、你自己导出的文件、你自己判断合不合规，风险你自己承担。
- **不要把凭据写进适配器文件，也不要放进 GitHub Secrets。** 适配器只读数据、不下单；
  凭据留在你本机（gh 用它自己的登录）。
- 没成交的委托（被拒、过期、撤单、部分成交）**比成交的更值钱** —— 成交率只能靠它们算出来。
- `ref_price` 是下单时的参考价（上一收盘价或当时最新价）；有它才能算成交价偏离。

### 2. 跑一次，看输出（什么都不提交）

```sh
python3 -m contrib.auto --adapter my_adapter.py --adapter-arg dir=我的导出目录
```

默认**只在本机** `out/` 里写一份载荷文件，屏幕上只有条数和统计数字，不打印你的任何一行数据。
想看逐笔就加 `--with-orders`；想先看会提交什么就加 `--dry-run`。
内置自测（合成数据，不联网）：`python3 -m contrib.auto --selftest`。

### 3. 交出去，然后挂上定时任务

```sh
python3 -m contrib.auto --adapter my_adapter.py --submit gh     # 全自动：gh 开 issue
python3 -m contrib.auto --adapter my_adapter.py --submit url    # 不用装 gh：浏览器预填，点一下提交
python3 -m contrib.auto --adapter my_adapter.py --print-schedule # 打印 cron / launchd / 任务计划的写法
```

- `--submit gh` 要你先装好并登录 GitHub CLI（`gh auth login`）；我们不读、不传、不打印任何 token。
- 交成功一次之后，窗口自动接续：下次只交上次之后的新数据，不会重复提交。
- 定时任务你自己装（我们不碰你的机器）。装好之后你就不用再管了。

## 提交前自己审一遍（4 条命令）

在仓库根目录跑：

1. **离线模块不联网、不起子进程**（只有 `submit.py` 会调 `gh` 和浏览器）：

   ```sh
   python3 -c 'import ast,sys
   for p in ["contrib/auto/contract.py","contrib/auto/pipeline.py","contrib/auto/redact.py","contrib/auto/cli.py","contrib/auto/adapters/csv_dir.py"]:
       t=ast.parse(open(p,encoding="utf-8").read())
       mods={a.name.split(".")[0] for n in ast.walk(t) if isinstance(n,ast.Import) for a in n.names}
       mods|={n.module.split(".")[0] for n in ast.walk(t) if isinstance(n,ast.ImportFrom) and n.module and n.level==0}
       bad=mods&{"socket","urllib","requests","http","subprocess","webbrowser"}
       print(("FAIL " if bad else "PASS ")+p, sorted(bad))
   '
   ```

2. **载荷里只有白名单字段**（把你的账号 / 姓名 / 手机号换成你导出文件里真实出现过的值）：

   ```sh
   grep -c '在这里填一个你导出文件里真实出现过的账号或姓名' out/contribution-*.json
   ```

   期望：`0`。

3. **载荷自校验通过**（结构、范围、逐笔事件与管线规整结果一致）：

   ```sh
   python3 -c 'import glob,json,sys; sys.path.insert(0,".");
   from contrib.auto.contract import validate_payload;
   p=sorted(glob.glob("out/contribution-*.json"))[-1];
   print("PASS" if not validate_payload(json.load(open(p,encoding="utf-8"))) else "FAIL")'
   ```

4. **载荷里没有绝对金额的净值**（净值一律归一化成窗口第一天 = 1.0）：

   ```sh
   python3 -c 'import glob,json; p=sorted(glob.glob("out/contribution-*.json"))[-1];
   d=json.load(open(p,encoding="utf-8"));
   print("PASS" if "cash" not in json.dumps(d) and "market_value" not in json.dumps(d) else "FAIL")'
   ```

## 脚本做什么、不做什么

- **只用 Python 标准库**，不用安装任何东西。
- **载荷由白名单构造**：只认 [SCHEMA-AUTO.md](SCHEMA-AUTO.md) 里列出的字段，
  适配器多给的字段一律丢掉并计数；自由文本（原因、策略名、场所标签、参数）只接受小写短标识，
  带空格、冒号、@、中文的写法会被丢掉 —— 账号、姓名、备注没有路径进载荷。
- **出门前再扫一遍**：载荷里任何字符串长得像邮箱、手机号、8 位以上数字、网址、
  绝对路径、长 token，就**不写文件也不提交**，只报规则名和字段路径。
- **不读凭据**：不读环境变量、不碰浏览器 cookie、不 import 本仓库的 `core`。
  文件名里带 auth / cookie / key / token / secret / password / credential / session 的文件直接跳过。
- **唯一会联网的一步是提交**：`contrib/auto/submit.py` 调 `gh` 或打开浏览器，
  而且只在 `--submit` 不是 none 时发生；正文走 `--body-file`，不放在命令行里。
- **只打印摘要不打印内容**：屏幕上只有条数、统计数字和文件名。

## 为什么值得交

我们的回测有一个**没被验证过的假设：零市场冲击** —— 假设挂 2 手和挂 200 手成交率一样、
成交价一样。真实市场里这几乎肯定不成立，但我们只有一个账户、样本太小，无法检验。

- **老办法（六列成交）回答不了成交率**：里面没有「没成交的委托」，也没有基准价。
- **自动路能回答**：不同委托手数下的成交率（`orders.by_lots_bucket`）、
  成交价相对参考价的偏离（`orders.slippage_bps`）、实际费用率。
- **你会拿回东西**：每次跑都会把你的成交率和池内中位数比一下
  （池内统计在 [pool_baseline.json](pool_baseline.json)，
  由 `contrib/pool_stats.py` 从收到的载荷重新生成）；汇总结论会写回仓库的 `docs/`。

**贡献者可选署名**：在 issue 里写一句「可以署名 @你的用户名」，我们会在致谢里列出；
不写就只记「一位贡献者」，不写你的账号。

## 我们怎么对待你交的数据

- 我们**不验证**数据的真伪（也没有办法验证），只当**线索**：结论里会写明
  「来自自愿提交、未经核实的成交记录」。
- **只做聚合统计**，不公开任何单个账户的成绩，不按账户排名。
  （注意：你自己贴在 issue 里的逐笔载荷是公开的，别人能自己算。）
- 不把数据转给第三方，不用于任何商业用途。
- 维护者用 `contrib/inbox_ingest.py` 把 issue 里的载荷校验后存到**本机的** `contrib/inbox/`
  （默认不入库），再跑 `contrib/pool_stats.py` 出池内统计。

## 怎么撤回

随时可以：删掉你开的 issue，或者在 issue 里说一声。我们会删掉 `contrib/inbox/` 里对应的文件，
重跑 `pool_stats.py`，并在本文件末尾记一行「某年某月收到一份撤回请求，已处理」（不写你的身份）。

能撤到什么程度，说清楚：

- 你自己删 issue：页面上的内容消失，但已经被 fork / 克隆 / 存档的副本我们删不到。
- 已经写进公开报告的**聚合统计**无法回退（它们不含单账户明细）。

## 风险提示

请不要提交你所在平台禁止外传的数据。是否允许导出与分享你自己的委托与成交记录，
**由你自己判断并负责**。
