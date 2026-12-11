# AGENTS.md —— 给 AI 的机器规格

本文件是机器可执行的规格；人读 `README.md`。

## 依赖

- Python ≥ 3.9（**实测 3.12**；3.9–3.11 未验证）
- 只用标准库：`json` `os` `sys` `time` `random` `datetime` `dataclasses` `typing` `io` `contextlib` `tempfile`
- 没有 `requirements.txt` / `pyproject.toml`，不需要安装，不需要虚拟环境

## 入口

| 命令 | 作用 | 退出码 |
|---|---|---|
| `python3 demo.py` | 跑全链路（合成数据，非真实行情），打印 `KNOWN` 行 | 0 正常 |
| `python3 selfcheck.py` | 重跑并核对 `KNOWN`、归因账本行数、合成数据声明 | 0 一致 / 1 不一致 |
| `CORE_PROFILE=stable python3 demo.py` | 必须报错（稳定版不存在） | 非 0 |

## 目录契约

- `core/` 只放与平台无关的纯逻辑。**禁止** import 任何 HTTP / cookie / 签名 / endpoint 代码。
- 适配器只能通过 `core/protocol.py` 的 `Broker` / `MarketData` 接入；实现放在**仓库外**。
- `out/` 是 demo 输出目录（已 `.gitignore`），不要提交。
- 新增核心模块必须同步 `docs/METHOD.md` 的口径说明。

## 配置开关

- `CORE_PROFILE`：只接受 `experimental`；其它值在 import 时抛 `RuntimeError`。
- `DEMO_OUT`：demo 输出目录（默认 `out/`）。
- 参数集中在 `core/config.py` 的 dataclass 里；demo 用 `dataclasses.replace` 覆盖成演示规模。
  **默认参数是通用示例，不是任何人的账户配置。**

## 验证命令（改动后必须跑）

    python3 demo.py && python3 selfcheck.py

期望：`selfcheck.py` 退出码 0，`KNOWN` 行与 `selfcheck.py` 里的 `EXPECTED` 一致。
若数字变了：**先查为什么变了**，不要直接改 `EXPECTED`。

## 已知边界

- 核心不做盈亏审计：权威口径是市场自己的成交记录。
- 竞价成交判定依赖「挂单前手数」；读不到就**不登记**（宁可漏记也不误记）。
- 卖空默认关闭（`short_sell_verified=False`）。
- `gate.check` 对未知 action 是 fail-closed（拒绝），不是放行。
