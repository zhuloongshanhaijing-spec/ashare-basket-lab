# 自动路载荷：采集什么 / 不采集什么 / 怎么用

> 怎么提交、怎么写适配器、提交前怎么自查，见 [README.md](README.md)。本页是载荷的字段清单。
> 老办法（六列成交）的字段见 [SCHEMA.md](SCHEMA.md)。

载荷是一份 JSON（`schema` 固定为 `contrib.auto.v1`），由 `contrib/auto` 生成。
**提交即公开。**

## 1. 顶层

| 键 | 类型 | 说明 |
|---|---|---|
| schema | 字符串 | 固定 `contrib.auto.v1` |
| batch_id | 字符串 | 批次号 = 假名 + 窗口 + 内容摘要的哈希；内容没变就不会变 |
| pseudonym | 字符串 | 本机随机生成的假名（`c-` 开头），**和你的账号无关**，只用来判断窗口是否重叠 |
| generated_at | 字符串 | 生成时间（带时区偏移） |
| window | 对象 | `since` / `until`：本次窗口（含两端） |
| venue | 字符串 | 你自己起的场所标签（小写短标识） |
| unit | 对象 | `qty` 固定 `shares`；`lot_size` 每手股数；`declared_by_adapter` 是适配器声明的原单位 |
| input | 对象 | `orders_seen` / `orders_kept` / `equity_points` / `dropped`（丢弃与降级计数）/ `daily_trimmed` |
| orders | 对象 | 见 2 |
| config | 对象 | 可选：你跑的策略参数。键是小写短标识，值只能是数字、布尔或小写短标识 |
| equity | 对象 | 可选：`days` / `start_nav`（恒为 1.0）/ `end_nav` / `max_dd_pct` |
| daily | 数组 | 可选：按日期的 `nav`（归一化）、`orders`、`filled`、`notional`、`fee` |
| order_events | 数组 | 只在 `--with-orders` 时出现：逐笔委托，见 3 |
| order_events_total / order_events_truncated | 整数 / 布尔 | 逐笔总数，以及是否因为长度上限被截断 |

## 2. orders（汇总）

| 键 | 说明 |
|---|---|
| total / filled_orders | 委托笔数 / 有成交的笔数 |
| fill_rate / share_fill_rate | 按笔的成交率 / 按股的成交率 |
| ordered_shares / filled_shares | 委托股数 / 成交股数 |
| filled_notional / fee_total | 成交金额 / 费用合计 |
| by_status | filled / partial / rejected / expired / cancelled 各多少笔 |
| by_type | limit / market / auction 各多少笔 |
| unfilled_reasons | 没成交的原因分布（小写短标识，未知记 `unknown`） |
| by_lots_bucket | 按委托手数分七桶：`1` / `2-5` / `6-10` / `11-20` / `21-50` / `51-100` / `101+`，每桶 `orders` / `filled_orders` / `ordered_shares` / `filled_shares` / `notional` |
| slippage_bps | 有参考价的成交：`n` / `median` / `p90` / `mean`，单位 bps，**正数 = 买贵了或卖便宜了** |
| filled_without_avg_price | 有成交但没有成交均价的笔数（金额按委托价近似） |

## 3. order_events（逐笔，只在 `--with-orders` 时）

每条只可能有下面这些键，缺省表示没有：

| 键 | 类型 | 说明 |
|---|---|---|
| ts | 字符串 | `YYYY-MM-DDTHH:MM`，适配器本地时间，**不带时区** |
| code | 字符串 | 6 位数字代码 |
| side | 字符串 | buy / sell |
| qty / filled_qty | 整数 | 委托股数 / 成交股数（永远是股） |
| price / avg_price / ref_price | 数字 | 委托价 / 成交均价 / 下单时的参考价 |
| status | 字符串 | 由成交量决定：filled / partial / rejected / expired / cancelled |
| reason / strategy | 字符串 | 小写短标识 |
| order_type | 字符串 | limit / market / auction |
| fee | 数字 | 费用 |

## 4. 不采集什么

- 凭据、cookie、token、密码、API key、session
- 账号、账户号、姓名、手机、邮箱、身份证、任何身份信息
- 当前持仓、仓位、市值、余额（净值只收归一化后的相对值）
- 委托号、席位、对手方、备注、自由文本
- 任何能定位到你这个人的东西

实现上：载荷的每个键都来自白名单（`contrib/auto/contract.py`）；适配器多给的字段丢掉并计数；
自由文本只接受 `^[a-z0-9][a-z0-9_.-]{0,23}$`；写文件前再扫一遍邮箱 / 手机号 / 8 位以上数字 /
网址 / 绝对路径 / 长 token，命中就拒绝写出。

## 5. 怎么用

- **只做聚合统计**：例如「不同委托手数下的成交率」「成交价相对参考价的偏离」这类跨账户统计。
- **不公开任何单个账户的成绩**，也不按账户排名。你自己贴在 issue 里的逐笔载荷是公开的，
  我们的报告里只写聚合结论。
- **不把数据转给第三方，不用于任何商业用途。**
- **可撤回**：删 issue 或说一声即可，细节见 [README.md](README.md)「怎么撤回」。
- **不验证真伪**：我们没有办法核实提交的数据，只当线索；结论里会写明来源是
  「自愿提交、未经核实的委托与成交记录」。

## 6. 能回答什么、不能回答什么

- **能回答**：按委托手数分桶的成交率；没成交的原因分布；成交价相对参考价的偏离
  （前提是你提供了 `ref_price`）；实际费用率；归一化净值与最大回撤。
- **回答不了**：绝对账户规模（我们不收）；策略本身的收益归因（没有持仓明细）；
  数据真伪（没有办法核实）。
- **样本限制**：每个窗口只交一次；同一假名的窗口重叠会被维护者侧跳过，避免重复计数；
  一个贡献者占全部委托的比例会一起公布（`top_contributor_share`），
  占比过高时结论只能当线索。
