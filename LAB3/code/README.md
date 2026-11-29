# 共记 · 多人共享记账

刘彦志，241220151，软件工程实验三。

Python 3.11 及以上，运行依赖全部来自标准库。启动本机服务后，用电脑浏览器操作。每个浏览器标签页独立保存登录会话，可开多个标签页扮演管理员、审核员和普通成员。

## 运行

在本目录打开终端执行以下命令。

```powershell
python -m shared_ledger serve --open
```

默认数据保存在用户目录 `.shared-ledger/ledger.db`。需要使用指定数据库时，`--db` 参数写在子命令之前。

```powershell
python -m shared_ledger --db ./data/demo.db demo
python -m shared_ledger --db ./data/demo.db serve --open
```

`demo` 只接受空数据库，创建周晴 `zhou`、林宁 `lin`、许言 `xuyan` 三个演示账号，密码均为 `Travel2026!`。周晴是管理员，许言兼任审核员。演示账本已审核收入 600 元、支出 450 元、余额 150 元，包含一份结算和发给林宁的单次更正授权。林宁可在“审核与更正”打开授权，将收入改为 400 元，核对余额 -50 元及结算 V1、V2。

演示账号仅在主动执行 `demo` 时创建。正常使用从“注册账号”和“创建账本”开始。邀请链接可复制分享，接收者需要访问同一个正在运行的本机服务。服务仅监听 127.0.0.1，供本机多会话演示。

## 功能与规则

- 账本、成员、管理员与审核员兼任，单次邀请，退出及净存钱额度最高者接任，并列时由退出者选择。
- 收支草稿、编辑、提交、撤回、审核、驳回，六种状态，记录版本冲突检查。
- 未结算已审核记录的更正或作废申请，经其他审核员批准后整体生效。
- 已结算记录取得管理员单次授权后直接更正金额，修订、授权消耗、结算新版本和日志原子提交。
- 类别、归属成员、日期、金额、状态的交集筛选及分页，分类统计、成员统计和历史结算。
- 月度预算创建后固定，用量到 80% 提醒，达到或超过额度提示。预算提示不新增支出拦截，普通支出仍检查余额。
- 共同存钱计划按起止日期内已审核收入累计进度，支出不扣减，收入更正后重算。
- 授权 CSV 导入、字段校验、来源编号去重，导入为普通草稿，仍需提交并由他人审核。
- 管理员和审核员按操作、UTC 日期、成功或拒绝结果查询日志，可追溯金额和版本变化。

金额输入统一使用自定义数字键盘，接受 0 至 20000 元及最多两位小数。数据库使用整数分。服务器对直接请求与导入再次校验。预算与历史修订保留原始内容。

实验二未定的规则在本版作以下实现选择。支出按参与人均分，尾差按成员 ID 排序逐分分配。最后成员退出或本人尚有待审记录及更正申请时，先处理再退出。管理员暂不允许给自己授权，已结算直接更正只开放金额。类别可停用，历史引用保留。日志保存至本地数据库被使用者移除为止。上述取舍供后续人工审阅。

真实资金侧的目标平台为支付宝小荷包。2026-11-29 已核实官方共享资金及校园小荷包接口定义，当前已确认用户尚未开通相关产品。企业因公付和校园接口用于本项目个人多人小荷包的适用性需进一步确认，生产资金接口尚未联调。当前可运行能力为本地 CSV 辅助记账和账面结算。

支付宝平台承担实际资金保管和操作，本地 SQLite 保存账务、审核、修订和对账资料。账面余额与未来的平台可用余额分别追溯。已结算授权更正更新本地记录与结算版本，实际退款或转出依据获准接口的最终结果。开通后还需完成账户授权、流水映射、验签去重、超时查询和恢复对账。

接口核查摘要随本文件末尾提供，完整证据见仓库 `docs/支付宝小荷包接口核查.md`。实验三采用桌面浏览器界面，保留原有九个模块。

## 构建与检查

构建和静态检查工具安装一次即可，运行程序无需这些工具。

```powershell
python -m pip install -r requirements-dev.txt
python -m build --no-isolation
python -m unittest discover -s tests -v
python -m ruff check shared_ledger tests
python -m pylint shared_ledger --persistent=n
python tasks.py count
python tasks.py zipapp
python benchmark.py
```

构建输出 `dist/` 下的 wheel、源码包和可选 zipapp。wheel 可以安装到新虚拟环境中验证。

```powershell
python -m pip install dist/shared_ledger_lab-1.0.0-py3-none-any.whl
shared-ledger --db ./installed-demo.db demo
shared-ledger --db ./installed-demo.db serve --port 8766
```

`python tasks.py zipapp` 输出 `dist/shared-ledger.pyz`，可直接使用 `python dist/shared-ledger.pyz serve` 启动。数据均写到所选数据库，构建产物不内置演示数据库。

## 源码与 UML 对应

| 模型 | 代码 |
| --- | --- |
| 用户与会话 | `auth.py` |
| 共享账本、成员、角色和邀请 | `members.py`、`domain.py` |
| 记录、修订、审核和单次授权 | `entries.py` |
| 结算版本、统计与查询 | `reporting.py` |
| 月度预算、计划和导入候选 | `extras.py` |
| 共享事务和数据关联 | `storage.py`、`schema.sql` |
| 组件图的业务接口 | `application.py`、`server.py` |
| 桌面操作界面 | `static/` |

运行日志和测试数据不进入 Git。`tests/` 覆盖权限、并发、重复操作、负余额、预算限制、导入和 HTTP 入口。实验报告记录实测结果及 AI 辅助过程。


## 小荷包接入状态与官方来源

已存在的接口定义包括共享资金账户详情 `alipay.fund.jointaccount.detail.query`、因公付账单查询 `alipay.fund.jointaccount.bill.query` 和校园小荷包咨询 `alipay.fund.jointaccount.school.account.consult`。其中企业签约文档要求联系支付宝分配场景码。取得实际获准产品和个人多人账户的授权范围后，再实施资金适配与联调。

- [官方账户详情文档](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountDetailApi.md)
- [官方因公付账单文档](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountBillApi.md)
- [官方企业签约查询文档](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountSignApi.md)
- [校园小荷包请求定义](https://github.com/alipay/alipay-sdk-java-all/blob/d240ec1a721da69d16f3b3d853efc5732c25712f/v2/src/main/java/com/alipay/api/request/AlipayFundJointaccountSchoolAccountConsultRequest.java)
