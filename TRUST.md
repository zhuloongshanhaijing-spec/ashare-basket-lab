# 自己审一遍（5 条可执行自查）

不信任是合理的。下面 5 条都可以在 1 分钟内跑完，输出是本仓库**当前状态**的真实结果。

## 1. 有没有网络库

    grep -rnE 'socket|requests|urllib|http[.]client|ftplib|smtplib|websocket' --include=*.py .

实测输出：**(no hits)**

## 2. 有没有读凭据路径

    grep -rniE 'cookie|token|password|secret|api_key|[.]env|auth' --include=*.py .

实测输出（3 条，全部无害）：

    ./core/config.py:17:PROFILE = os.environ.get("CORE_PROFILE", "experimental")
    ./core/__init__.py:7:- **不包含任何交易平台 / 券商的对接代码**（HTTP、cookie、签名、endpoint 一律没有）。
    ./demo.py:47:    out_dir = out_dir or os.environ.get("DEMO_OUT") or os.path.join(HERE, "out")

第 1、3 条是环境变量名（`CORE_PROFILE` / `DEMO_OUT`），第 2 条是文档里声明「没有 cookie」。

## 3. 断网跑一遍 demo

    python3 demo.py && python3 selfcheck.py

不需要网络；`selfcheck.py` 退出码应为 0。

## 4. 确认候选包里没有下单代码

    grep -rnE 'def (buy|sell|submit|place_order|cancel)' --include=*.py .

实测输出（3 条，全在协议定义里）：

    ./core/protocol.py:35:    def buy(self, code: str, price: float, lots: int) -> Mapping[str, object]:
    ./core/protocol.py:38:    def sell(self, code: str, price: float, lots: int) -> Mapping[str, object]:
    ./core/protocol.py:41:    def cancel(self, order_id: str) -> Mapping[str, object]:

这三个是 `typing.Protocol` 的**接口声明**，没有实现。真正的下单由你在仓库外实现。

## 5. 读 LICENSE 与免责

- `LICENSE`：MIT。
- `README.md` 顶部：实验版、可能亏钱、不构成投资建议、不承担损失、
  你自己的账户与合规责任自负。

## 附：给「你自己的 AI」的审阅提示词

把下面这段整段贴给你自己的 AI，让它独立审一遍：

> 请审计当前目录这个 Python 仓库，只用只读命令（grep / cat / 统计），不要改文件、不要联网。
> 回答 6 个问题，每条给出你实际跑的命令和输出：
> 1) 有没有 import 或调用任何网络库（socket / requests / urllib / http）？
> 2) 有没有读取凭据、cookie、token、密码、API key 或 `.env`？
> 3) 有没有真正下单的代码（不是 Protocol 接口声明，而是会发出委托的实现）？
> 4) `demo.py` 用的数据是真实行情还是合成数据？文件里有没有写明？
> 5) `README.md` 与 `docs/HONEST-DISCLOSURE.md` 有没有把回测数字和实盘数字、限定条件写在一起？
> 6) `LICENSE` 与免责声明是否自洽？
> 最后给一句结论：这个仓库能不能在**不联网、不接任何账户**的条件下安全地跑一遍 demo。
