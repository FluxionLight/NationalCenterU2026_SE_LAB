# 后端

`shared_ledger/` 保存 Python 业务服务、HTTP 接口及 SQLite 表结构，`tests/` 保存业务和 HTTP 测试，`benchmark.py` 用于性能测量。

在本目录运行：

```powershell
python -m shared_ledger serve --open
python -m unittest discover -s tests -v
python benchmark.py
```

后端在源码运行时读取同级项目目录 `frontend/` 中的界面，通过 HTTP 提供静态资源和 `/api/*` JSON 接口。数据库默认在用户目录 `.shared-ledger/ledger.db`，也可以用 `--db` 指定路径。

在项目根目录可直接执行 `python run.py serve --open`。构建配置仍统一位于根目录 `pyproject.toml`。
