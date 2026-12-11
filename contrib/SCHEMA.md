# 成交记录：采集什么 / 不采集什么 / 怎么用

> 提交方式与提交前的自查命令见 [README.md](README.md)。本页是字段与用途清单。

## 1. 采集什么

只有下面这四样，别的一律不收。1.1 与 1.2 由 `contrib/export_trades.py` 生成。

### 1.1 逐笔成交 `trades.jsonl`（默认模式；**提交即公开**）

一行一条 JSON，字段**只有这六个**：

| 字段 | 类型 | 说明 |
|---|---|---|
| date | 字符串 | 成交日期，原样保留你导出的写法 |
| code | 字符串 | 标的代码 |
| side | 字符串 | buy 或 sell |
| price | 数字 | 成交价 |
| lots | 整数 | 手数（不是股数） |
| fee | 数字 | 费用 |

### 1.2 聚合摘要 `summary.json`（`--aggregate`；**提交即公开，但只有统计数字**）

| 键 | 类型 | 说明 |
|---|---|---|
| schema | 字符串 | 固定 `contrib.summary.v1` |
| trades | 整数 | 成交笔数 |
| buy_trades / sell_trades | 整数 | 买入 / 卖出笔数 |
| by_lots | 数组 | 按手数分桶，每桶 `lots_bucket` / `trades`（笔数）/ `amount`（金额） |
| total_amount | 数字 | 成交金额合计 = Σ price × lots × lot_size |
| total_fee | 数字 | 费用合计 |
| avg_amount_per_trade | 数字 | 平均每笔金额 |
| date_range | 对象 | `first` / `last`：最早与最晚的成交日期（原样保留） |
| symbol_count | 整数 | 不同标的的数量 |
| lot_size | 整数 | 算金额用的每手股数（`--lot-size`，默认 100） |

分桶固定七档：`1` / `2-5` / `6-10` / `11-20` / `21-50` / `51-100` / `101+`。
空桶也保留（`trades` 为 0），方便跨人合并。

**摘要里没有 code、没有 price、没有逐笔 date**；`date_range` 是唯一的日期信息，
只有最早和最晚两个（日期写法解析不了时，按字符串比较取最早 / 最晚）。

### 1.3 可选：净值曲线 `equity.jsonl`（默认模式加 `--equity`）

一行一条，字段 `date` / `equity`。`equity` 是**归一化净值**（脚本按文件顺序把第一行当 1.0），
不是绝对金额 —— 绝对净值等于公开你的账户余额，我们不收。

### 1.4 可选：核心逻辑跑你自己的数据的输出 `backtest.jsonl`

如果你把 `core/` 的选池、再平衡、闸门、集合竞价接在**你自己的历史数据**上跑过
（驱动和适配器写在仓库外，本仓库不提供），可以把归因账本 `attribution.jsonl`
（`core/attribution.py` 的格式）交给我们。它比六列多两样有用的东西：没成交的委托
（`auction-unfilled`）和被闸门拒绝的意图（`intent` 里 `approved` 为 false）。

它同样是**逐笔明细**（含时间、代码、价格、手数），公开程度与 `trades.jsonl` 相同。
提交前用下面这条命令剥成 `backtest.jsonl`（在仓库根目录跑；账本不在 `out/` 就改路径）：

    python3 - <<'PY' > backtest.jsonl
    import json
    KEEP = {"ts", "type", "arm", "code", "action", "side", "lots", "price",
            "amount", "fee", "prev_close", "approved"}
    TYPES = {"intent", "fill", "auction-bid", "auction-unfilled"}
    with open("out/attribution.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("type") in TYPES:
                print(json.dumps({k: v for k, v in r.items() if k in KEEP},
                                 ensure_ascii=False, sort_keys=True))
    PY

只保留四类记录（intent / fill / auction-bid / auction-unfilled）和这些字段：
`ts`、`type`、`arm`、`code`、`action`、`side`、`lots`、`price`、`amount`、`fee`、
`prev_close`、`approved`。

被这条命令丢掉的东西**不要提交**：

- `reason`、`gate_reason`、`detail`（自由文本，里面有持仓市值、预算已用这类数字）
- `target_value`（目标市值），以及 `pool-selected`、`rebalance-done` 记录
- `report.md`（最后一行是「持仓 N 只，合计市值」）
- `demo.py` 的输出（合成数据，不用提交）

`arm` 是你自己起的臂名，提交前确认里面没有你的名字或账号。

## 2. 不采集什么

- 凭据、cookie、token、密码、API key、session
- 账号、账户号、姓名、手机、邮箱、身份证、任何身份信息
- 当前持仓、仓位、市值、余额（净值曲线只收归一化后的相对值）
- 委托号、席位、对手方、备注
- 任何能定位到你这个人的东西

导出脚本会主动丢弃表头（或 JSON 键）里的敏感列；如果输入或输出文件名里带
auth / cookie / key / token / secret / password / credential / session，
它会**拒绝执行**（退出码 2）。

注意：回测输出（1.4）脚本不管，剥字段的那条命令要你自己跑，跑完自己看一遍。

## 3. 怎么用

- **只做聚合统计**：例如「不同委托手数下的成交率」「成交价相对基准价的偏离」这类跨账户统计；
  能回答到哪一步见本节末尾。
- **不公开任何单个账户的成绩**，也不按账户排名。你自己贴在 issue / PR 里的逐笔文件是公开的，
  我们的报告里只写聚合结论。
- **不把数据转给第三方，不用于任何商业用途。**
- **可撤回**：删掉 issue / PR 或说一声即可，细节见 [README.md](README.md)「怎么撤回」。
- **不验证真伪**：我们没有办法核实提交的数据，只当线索；结论里会写明来源是
  「自愿提交、未经核实的成交记录」。
- **结论会写回仓库**（例：不同委托手数下的成交率与冲击），并附样本量与限定条件。
  **贡献者可选署名**：在 issue / PR 里写「可以署名 @你的用户名」即可；不写就只记「一位贡献者」。

### 能回答什么、不能回答什么

- 六列逐笔与摘要能回答：成交手数与金额的分布、买卖笔数、实际费率（total_fee ÷ total_amount）、
  时间跨度、标的数量。
- 六列回答不了：成交率（没有未成交的委托）、市场冲击（没有基准价）。
- `backtest.jsonl` 能补上：竞价委托的成交率（`auction-bid` 对 `auction-unfilled`）、
  闸门拒绝率（`intent` 的 `approved`）。
- 仍然回答不了成交价相对市场价的偏离：本仓库核心把成交价记成委托价，不是出清价。
  所以「冲击」目前只能给线索，不能下结论。
