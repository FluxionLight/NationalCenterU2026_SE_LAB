# 共记 · 多人共享记账

共记用于多人共同记录收支、审核账目、查看预算与结算历史。Python 3.11 及以上即可运行，运行依赖全部来自标准库。界面在电脑浏览器中打开，数据保存在本机 SQLite 数据库。

维护者：刘彦志（241220151）。[项目仓库](https://github.com/FluxionLight/NationalCenterU2026_SE_LAB)

## 启动

在项目根目录执行：

```powershell
python run.py serve --open
```

Windows 也可以双击 `启动.cmd`。默认访问地址是 `http://127.0.0.1:8765`，数据库默认保存在用户目录的 `.shared-ledger/ledger.db`。正常使用从注册账号、创建账本开始。

需要演示数据时，指定一个空数据库：

```powershell
python run.py --db ./data/demo.db demo
python run.py --db ./data/demo.db serve --open
```

`--db` 写在子命令前。演示账号为 `zhou`、`lin`、`xuyan`，密码均为 `Travel2026!`。`demo` 只接受空数据库，不覆盖已有账目。每个浏览器标签页独立保存登录会话，可分别登录三类角色。

## 当前功能

| 模块 | 主要内容 |
| --- | --- |
| 账本与成员 | 创建账本、角色兼任、单次邀请、退出与管理员接任 |
| 收支记账 | 草稿、编辑、提交、撤回、审核、驳回和作废 |
| 审核与更正 | 未结算更正申请，已结算记录的单次授权更正 |
| 查询与统计 | 类别、成员、日期、金额、状态组合查询与汇总 |
| 共同结算 | 均分与尾差处理，结算快照和历史版本 |
| 月度预算 | 预算创建后固定，达到 80% 提醒，超额提示 |
| 存钱计划 | 按期间内已审核收入累计进度 |
| 自动记账 | 本地 CSV 校验、去重及草稿导入 |
| 操作日志 | 成功与拒绝操作查询，金额及版本追溯 |

单笔输入接受 0 至 20000 元，最多两位小数，数据库统一保存整数分。更正后的账面余额可以为负，普通支出仍检查余额。具体权限与实现取舍见[架构说明](docs/architecture.md)及[设计决策](docs/decisions.md)。

当前服务仅监听本机地址。邀请接收者必须访问同一个正在运行的服务；跨电脑共享、远程部署和移动客户端尚未实现。

真实资金侧拟接入支付宝小荷包。已核查到官方共享资金及校园小荷包接口定义，但个人多人场景适用性仍待确认，相关产品尚未开通，当前程序没有真实资金操作或自动资金同步。详见[资金接入说明](docs/alipay-integration.md)。

## 开发与验证

自动化测试无需安装第三方依赖：

```powershell
python tasks.py test
```

构建和代码检查工具安装到虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m ruff check backend run.py tasks.py tools
.\.venv\Scripts\python -m pylint backend/shared_ledger --persistent=n
.\.venv\Scripts\python -m build --no-isolation
python tasks.py count
python tasks.py zipapp
```

软件分析、测试与修复使用独立的开发工具，运行时仍只依赖标准库：

```powershell
.\.venv\Scripts\python tools/quality_gate.py
.\.venv\Scripts\python -m pytest --cov=shared_ledger --cov-branch
.\.venv\Scripts\python -m pytest test/unit --cov=shared_ledger.domain --cov-branch --cov-fail-under=80
```

`test/README.md` 说明测试、崩溃回放和 Linux Atheris 环境的复现步骤；`analyze/README.md` 说明逐项告警判断。GitHub Actions 同时检查 Python 3.11 和 3.14，其中 3.14 任务执行模糊测试。Atheris 3.1.0 仅在 Linux、Python 3.14 及以上安装，本项目运行与普通测试仍支持 Python 3.11。

`dist/` 保存构建结果，`build/`、缓存、数据库和虚拟环境均不进入 Git。安装 wheel 或直接运行 zipapp：

```powershell
python -m pip install dist/shared_ledger-1.0.0-py3-none-any.whl
shared-ledger --db ./data/installed.db demo
shared-ledger --db ./data/installed.db serve --port 8766
python dist/shared-ledger.pyz --db ./data/archive.db check
```

`python backend/benchmark.py` 使用独立临时数据库，运行单账本 1000 条记录、20 客户端的本机 HTTP 性能测试。测试数据不写入正常账本。已有实测基线与复现方法见[验证说明](docs/verification/README.md)。

## 项目目录

```text
SE/
├── frontend/            # HTML、CSS、JavaScript 界面
├── backend/
│   ├── shared_ledger/   # Python 业务服务、HTTP 接口与数据库结构
│   ├── tests/           # 业务与 HTTP 自动化测试
│   ├── build_support.py # 构建时打包前端资源
│   └── benchmark.py     # 性能测试
├── tools/               # 构建验证、静态检查、崩溃回放与 UML 渲染
├── test/                # 边界单元测试、集成测试、模糊输入与结果
├── analyze/             # 告警核对、植入对照与修复前源码
├── docs/                # 需求、架构、决策、接口与开发记录
│   ├── uml/             # 一套 PlantUML 源文件与对应图片
│   ├── screenshots/     # 当前程序界面截图
│   ├── evidence/        # 官方接口核查证据
│   └── verification/    # 当前验证结果与性能基线
├── pyproject.toml       # 包信息、构建及代码风格配置
├── requirements-dev.txt # 开发工具版本
├── tasks.py             # 源码统计及 zipapp 构建
├── run.py               # 从根目录启动后端及界面
└── 启动.cmd             # Windows 启动入口
```

前端通过 `/api/*` JSON 接口访问后端，开发时编辑 `frontend/` 后刷新页面即可。统一启动入口会提供前端页面和后端接口；构建产物内自动包含所需前端资源，源码目录只保留一份。[前端说明](frontend/README.md)与[后端说明](backend/README.md)分别介绍两个目录的职责。

设计图、文档和代码均按同一个项目维护。早期课程报告、安卓静态界面稿和原始沟通记录通过原有提交及标签追溯，当前目录不再保存重复副本，见[版本与资料追溯](docs/history.md)。

## 文档入口

- [实验报告（Markdown）](docs/实验报告.md)
- [软件分析、测试与修复报告（Markdown）](docs/软件分析测试与修复报告.md)
- [需求说明](docs/requirements.md)
- [架构、数据与业务流程](docs/architecture.md)
- [本机 HTTP 接口](docs/api.md)
- [设计决策与待办](docs/decisions.md)
- [支付宝小荷包接入核查](docs/alipay-integration.md)
- [AI 辅助与开发记录](docs/development.md)
