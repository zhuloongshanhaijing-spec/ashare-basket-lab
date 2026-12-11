# 第三方声明

**无第三方代码。** 本仓库的运行时依赖只有 Python 标准库。

## 依据（实测，命令与真实输出如下）

    $ python3 -c "<AST 扫描候选目录全部 .py，列出所有 import 的顶层模块>"

    py_files=13
    local_modules=['core', 'demo']
    stdlib_modules=['argparse', 'contextlib', 'csv', 'dataclasses', 'datetime', 'io', 'json', 'os', 'random', 'sys', 'tempfile', 'time', 'typing']
    third_party_modules=[]

结论：

- `local_modules` 是本仓库自己的模块（`core/` 包与 `demo.py` / `selfcheck.py`）；
- `stdlib_modules` 全部落在 Python 标准库内；
- `third_party_modules` 为空 —— **没有第三方依赖**。

补充核对：

- 没有 `requirements.txt` / `pyproject.toml` / `setup.py`；
- 没有 vendored 代码、没有二进制文件、没有数据文件；
- 没有复制任何第三方项目的代码片段。

## 关于来源

本核心的**规则口径**（选池、再平衡阈值、成本闸门、竞价成交判定）来自一个未公开的
内部研究仓库，按「只重写与平台无关的纯逻辑」的原则重新实现：
未复制任何对接代码（HTTP / cookie / 签名 / endpoint），也未复制任何账户数据。
