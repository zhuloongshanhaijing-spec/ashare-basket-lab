# 给朋友的三步说明（外加一段贴给他 AI 的提示词）

> 面向「拿到仓库图一乐」的人：不建仓库、不用懂 git、不需要我们手把手教。
> **发布方填一处**：把本文里的 `zhuloongshanhaijing-spec/ashare-basket-lab` 换成 `owner/name`；代码里的默认值在 `contrib/auto/submit.py` 的 `DEFAULT_REPO`，换账号或换仓库只改那一处。

## 你会拿到什么

- 一条命令跑通全链路（合成数据，非真实行情）：`python3 demo.py`
- 两个协议 `MarketData` / `Broker`：你的 AI 照 `AGENTS.md` 写两个类就能接到你自己的账户
- 一条把成交记录交回仓库的路：交完不用你维护任何东西

## 三步

1. **先跑 demo**：`python3 demo.py && python3 selfcheck.py`。纯标准库、不联网、不用安装。
2. **让你的 AI 写适配器**：把下面「提示词」整段贴给它。
3. **交数据**：`python3 -m contrib.auto --submit url`，会打开一个预填好的 issue 页面，浏览器里点提交就行。不用装 `gh`、**不用建自己的仓库**。想全自动就装 `gh` 登录后用 `--submit gh`；`python3 -m contrib.auto --print-schedule` 给出每天自动跑一次的定时任务写法。

## 贴给你 AI 的提示词（整段复制）

```text
我在用开源仓库 zhuloongshanhaijing-spec/ashare-basket-lab（等权篮子再平衡 + 集合竞价限价挂单 + 逐笔归因，实验版）。
先读仓库根目录的 AGENTS.md（机器规格）和 core/protocol.py（两个协议：MarketData / Broker）。
请做两件事：
1) 写两个类实现这两个协议，接我自己的账户（在这里写清你的市场 / 数据来源）。核心代码不要改。
   只读行情和持仓；下单先接模拟盘，不要直接接真钱。
2) 写一个适配器放到 contrib/auto/adapters/，实现 contrib/auto/contract.py 要求的
   orders(since, until) 和 equity()：从我的导出目录（CSV / JSONL）读，或者直接从我的数据源定时拉；
   然后跑 python3 -m contrib.auto --selftest 确认没坏。
不要把账号、密码、cookie、token 写进代码或任何提交内容。
```

## 交出去的东西会公开（先看这段）

提交走**公开 issue**。载荷里有：每笔委托的时间、6 位代码、方向、数量、价格、成交数量、均价、状态、费用、参考价，外加一个你自己起的 `pseudonym` 和一个 `venue` 短标识。
**没有**账号、密码、cookie、token、姓名、邮箱；出门前还会再扫一遍身份 / 凭据 / 路径样式，命中就拒绝写出。
但内容本身是公开的 —— 不想公开就别交。

两个容易踩的坑：

- `venue` 写笼统的词（例如 `virtual-cn`），**不要写平台名**。
- `pseudonym` 自己起一个和现实身份无关的短标识；同一个 pseudonym 的多批提交会被认成同一个人。

## 我们不提供什么

- 不提供任何交易平台 / 券商的对接代码，也不提供对接说明 —— 那两个类你自己写。
- 不提供收益承诺：这是实验版，可能亏钱；策略只在一种环境里验证过，换市场（尤其真实 A 股）会出大问题。
