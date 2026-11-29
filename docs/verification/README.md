# 验证说明

## 自动化与代码检查

在项目根目录运行：

```powershell
python tasks.py test
python -m ruff check backend run.py tasks.py tools
python -m pylint backend/shared_ledger --persistent=n
python tasks.py count
```

`backend/tests/test_workflows.py` 覆盖权限、金额、状态、并发邀请、退出接任、授权更正、回滚、旧版本、预算与导入。`backend/tests/test_http.py` 使用真实本机 HTTP 服务覆盖传输、来源和请求格式。拆分后的结果保存在同目录的 `tests.txt`、`style.txt` 与 `source-count.json`。

## 构建与独立运行

```powershell
python -m build --no-isolation
python tasks.py zipapp
python tools/verify_build.py
```

wheel、源码包和 zipapp 在 `dist/` 生成，不提交到 Git。构建会从 `frontend/` 加入三个界面资源，后端源码中不维护资源副本。验证时在项目目录外使用独立数据库初始化 demo、执行完整性检查，并读取主页、脚本、样式及健康接口；源码包还需独立重建 wheel。当前构建验证摘要见 `build.json`。

## 性能基线

`performance-baseline.json` 保留 2026-11-29 的真实本机 HTTP 测试结果：单账本 1000 条记录、20 客户端，每类 100 次请求。查询 100%、普通提交 97% 在 2 秒内正确完成，统计 100% 在 5 秒内正确完成。数据库完整性正常。

该数据是当时环境的结果，目录迁移没有改变业务算法。需要在自己的机器重新测量时执行 `python backend/benchmark.py`，其输出包括时间、正确结果数、P95 与阈值通过率。测试使用临时数据库，结束后清理。

支付宝真实资金接口尚未开通及联调，本地测试不覆盖其平台权限、资金订单、通知验签与恢复对账。
