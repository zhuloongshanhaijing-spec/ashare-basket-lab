# 贡献成交记录（自愿 · 零服务器）

> **先说清楚：提交就是公开。**
> 文件通过**公开的 issue 或 PR** 交给我们，所以里面的每一行任何人都能看到，
> 还会带上你的 GitHub 账号。文件里没有身份列，但**算不上匿名**。

## 三种选择（选一种就行）

| 你愿意公开什么 | 跑什么 | 交什么 |
|---|---|---|
| **什么都不公开** | 什么都不用跑 | 什么都不用交 |
| 只公开统计数字 | `python3 contrib/export_trades.py --input my_export.csv --aggregate` | `summary.json` |
| 公开逐笔成交 | `python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl` | `trades.jsonl`（可选 `equity.jsonl`、`backtest.jsonl`） |

- 提交**逐笔记录** = 你愿意公开自己的成交记录：**日期 / 代码 / 方向 / 价格 / 手数 / 费用**
  （附净值曲线还会公开每日的相对净值）。
- 不愿公开逐笔，就只提交 `--aggregate` 生成的 `summary.json`：只有笔数、买入 / 卖出笔数、
  按手数分桶的笔数与金额、总费用、平均每笔金额、日期范围、标的数量，
  **没有代码、价格、逐笔日期**。
- **两者都不交，完全不影响你使用本仓库的全部功能。** 我们没有服务器：不跑任何联网采集器，
  不做遥测，不接收任何推送 —— 我们不知道你有没有运行过它。

## 为什么值得交

我们的回测有一个**没被验证过的假设：零市场冲击** —— 假设挂 2 手和挂 200 手成交率一样、
成交价一样。真实市场里这几乎肯定不成立，但我们只有一个账户、样本太小，无法检验。
你的记录能帮我们回答：**不同委托手数下的成交率与冲击**（大单是不是更难成交、成交价偏离多少）。

**结论会写回仓库**（`docs/` 下的报告），写清样本量与限定条件。
**贡献者可选署名**：在 issue / PR 里写一句「可以署名 @你的用户名」，我们会在致谢里列出；
不写就只记「一位贡献者」，不写你的账号。

先说清楚能回答到哪一步（详见 [SCHEMA.md](SCHEMA.md) 第 3 节）：六列成交记录里没有
「没成交的委托」，也没有基准价，所以单靠它算不出成交率和冲击，只能算成交手数与金额的分布、
实际费率；成交率要靠可选的回测输出里的未成交记录来补（做法见 [SCHEMA.md](SCHEMA.md) 1.4）。

## 怎么提交

1. 从你自己的交易记录里导出成交明细（CSV 或 JSONL），表头至少要有
   日期 / 代码 / 方向 / 价格 / 手数 / 费用（脚本认得常见的中英文写法）。
   **`lots` 必须是手数**；导出里是股数的话，先除以每手股数。
2. 跑脚本（二选一）：

   ```sh
   # 只交摘要
   python3 contrib/export_trades.py --input my_export.csv --aggregate

   # 交逐笔（会公开）
   python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl

   # 可选：再附一条净值曲线（输出已归一化，第一行 = 1.0）
   python3 contrib/export_trades.py --input my_export.csv --output trades.jsonl --equity my_equity.csv
   ```

   1 手不是 100 股时，聚合模式加 `--lot-size N`（金额 = 价格 × 手数 × N）。
   （可选）把核心逻辑接在你自己数据上跑过的，另有 `backtest.jsonl`，做法见 [SCHEMA.md](SCHEMA.md) 1.4。
3. 按下面 5 条命令**自己审一遍**输出文件。
4. 开一个 issue（把文件拖进评论框）或 PR，在正文里写清：这是逐笔记录还是摘要、是否同意署名。

## 提交前自己审一遍（5 条命令）

在仓库根目录跑；你跑的是哪种模式，就看对应的那条。

1. **脚本只 import 标准库，没有联网 / 子进程调用**

   ```sh
   grep -nE '^(import|from) |socket|urllib|requests|http|subprocess|os.system|popen' contrib/export_trades.py
   ```

   期望：只有 `import argparse` / `csv` / `datetime` / `json` / `os` / `sys` 这几行。

2. **逐笔输出只有白名单六列**（默认模式）

   ```sh
   python3 -c 'import json; ks=set(); [ks.update(json.loads(l)) for l in open("trades.jsonl", encoding="utf-8") if l.strip()]; print("PASS" if ks <= set("date code side price lots fee".split()) else "FAIL", sorted(ks))'
   ```

   期望：`PASS ['code', 'date', 'fee', 'lots', 'price', 'side']`

3. **你导出文件里的敏感值，一个都不在输出里**（把引号里的字换成你导出文件里真实出现过的账号 / 姓名 / 手机号）

   ```sh
   grep -c '在这里填一个你导出文件里真实出现过的账号或姓名' trades.jsonl
   ```

   期望：`0`（聚合模式把文件名换成 `summary.json`）

4. **聚合摘要里只有统计字段**（`--aggregate`）

   ```sh
   python3 -c 'import json; d=json.load(open("summary.json", encoding="utf-8")); ok=set(d) <= set("schema trades buy_trades sell_trades by_lots total_amount total_fee avg_amount_per_trade date_range symbol_count lot_size".split()) and all(set(b) <= {"lots_bucket","trades","amount"} for b in d["by_lots"]); print("PASS" if ok else "FAIL", sorted(d))'
   ```

   期望：`PASS [...]`，并且 `date_range` 里只有最早和最晚两个日期。

5. **行数对得上**（默认模式）

   ```sh
   wc -l < trades.jsonl
   ```

   期望：等于脚本打印的「写出 N 行」。聚合模式改看
   `python3 -c 'import json; print(json.load(open("summary.json", encoding="utf-8"))["trades"])'`，
   应等于「计入 N 行」。

## 粘给你自己的 AI 的审阅提示词

把下面这段整段贴给你自己的 AI，让它独立审一遍脚本：

> 请审计 `contrib/export_trades.py` 这一个 Python 脚本。只用只读命令（cat / grep / 统计），
> 不要改文件、不要联网、不要运行它（我的真实导出文件就在同目录）。逐条回答，每条都给出你实际跑的命令和输出：
>
> 1) 它 import 了哪些模块？有没有网络库（socket / urllib / requests / http）或 subprocess / os.system？
> 2) 它会打开哪些文件读、哪些文件写？除了 --input / --equity 指定的输入和它自己写的输出文件，
>    还会读或写别的东西吗？有没有 import 本仓库的 core / engine？
> 3) 它会不会把输入文件的内容打印到屏幕？打印的每一行是什么？
> 4) 输出里可能出现哪些字段？有没有任何路径会把账号、姓名、手机、持仓、仓位、市值、余额写进输出？
> 5) 输入或输出文件名里带 token / cookie / auth / key / secret / password / credential / session
>    时会怎样？退出码是多少？会不会先打开文件？
> 6) `--aggregate` 写出的是什么文件？有哪些键？有没有任何逐笔的代码、价格或日期明细？
> 7) `--equity` 写出的 equity 是绝对金额还是归一化值？
>
> 最后给一句结论：把一份带账号、姓名、手机号列的真实成交导出交给它，输出里是否只会有
> date / code / side / price / lots / fee 六列，或只有统计数字的摘要。

## 脚本做什么、不做什么

- **只用 Python 标准库**（argparse / csv / datetime / json / os / sys），不用安装任何东西。
- **不联网**：没有 socket / urllib / requests，也没有子进程调用。
- **不上传**：脚本只在你本机生成文件，不会把任何内容发到任何地方；提交是你自己把文件贴进 issue / PR。
- **只读你指定的文件**：只打开 `--input` 和 `--equity`；只写输出文件（聚合模式只写 `summary.json`）。
  不读环境变量，不碰浏览器和 cookie，不 import 本仓库的 `core` / `engine`。
- **敏感文件名直接拒跑**：输入或输出文件名里带 auth / cookie / key / token / secret / password /
  credential / session，退出码 2，输入文件连打开都不会。（`key` 命中得很宽，`monkey.csv` 也会被拒；改名即可。）
- **敏感列丢弃**：输出只保留白名单六列。表头或 JSON 键里出现 account / cookie / token / password /
  name / phone / email / id_card / balance / holdings / position / market_value / order_id / seat /
  counterparty 及其中文写法（账号、姓名、手机、邮箱、身份证、持仓、仓位、市值、余额、委托号、席位、
  对手方）时，这些列被丢掉，并提示丢了几个。
- **只打印摘要不打印内容**：屏幕上只有条数和文件名，不会打印你文件里的任何一行。

## 我们怎么对待你交的数据

- 我们**不验证**数据的真伪（也没有办法验证），只当**线索**：结论里会写明
  「来自自愿提交、未经核实的成交记录」。
- **只做聚合统计**，不公开任何单个账户的成绩，不按账户排名。
  （注意：你自己贴在 issue / PR 里的逐笔文件是公开的，别人能自己算。）
- 不把数据转给第三方，不用于任何商业用途。
- 字段清单与用途见 [SCHEMA.md](SCHEMA.md)。

## 怎么撤回

随时可以：删掉你开的 issue / PR，或者在 issue 里说一声。我们会删除你提交的文件和由它派生出的
中间数据，并在本文件末尾记一行「某年某月收到一份撤回请求，已处理」（不写你的身份）。

能撤到什么程度，说清楚：

- 你自己删 issue / PR：页面上的内容消失，但已经被 fork / 克隆 / 存档的副本我们删不到。
- 已经合进仓库的 PR：我们会再提一个删除提交，但 Git 历史里可能还留有痕迹。
- 已经写进公开报告的**聚合统计**无法回退（它们不含单账户明细）。

## 风险提示

请不要提交你所在平台禁止外传的数据。是否允许导出与分享你自己的成交记录，
**由你自己判断并负责**。
