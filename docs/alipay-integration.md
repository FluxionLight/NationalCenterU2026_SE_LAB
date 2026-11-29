# 支付宝小荷包接口核查与资金接入方案

核查日期为 2026 年 11 月 29 日。关联 REQ-009、REQ-014、REQ-018、REQ-021、REQ-022、REQ-023、REQ-026、REQ-027。

## 核查结论

支付宝官方 SDK 已收录 `alipay.fund.jointaccount.*` 共享资金接口，涵盖账户、成员、资金和计划相关操作。其中校园账户咨询接口明确标注“小荷包”。官方 Java V3 文档中已核实的账单、签约结果和成员能力面向因公付、企业账户或员工场景。本项目面向亲友共用的个人多人小荷包，其产品适用范围和申请条件仍需支付宝确认。用户已于本轮沟通确认尚未开通相关产品。[官方 SDK](https://github.com/alipay/alipay-sdk-java-all)、[因公付账单查询](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountBillApi.md)、[企业签约结果查询](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountSignApi.md)

本项目将支付宝小荷包确定为目标真实资金平台，接入状态为“个人多人场景适用性待核实、产品未开通、生产联调未完成”。实际资金由支付宝平台保管和执行操作，SQLite 保存本程序的账务、审核、修订和对账资料。当前软件已经实现的能力为本地记账、CSV 辅助导入和账面结算。

核查不包含已登录开放平台控制台的可开通产品列表，也没有向生产资金接口发送请求。结论依据为公开官方资料和官方 SDK，后续应按实际获准产品补充验证。

## 已核实的官方资料

以下编号供需求说明、报告和审查记录引用。接口名称和描述来自官方发布内容，表内“需核实”表示本项目接入尚缺的资料。

| 来源编号 | 资料或接口 | 已核实内容 | 本项目需核实内容 |
| --- | --- | --- | --- |
| EXT-ALIPAY-01 | 官方 Python、Java SDK | SDK 收录共享资金请求类，Java SDK 还有校园小荷包咨询接口 | 个人多人小荷包可用产品及接口清单 |
| EXT-ALIPAY-02 | `alipay.fund.jointaccount.detail.query` | V3 文档说明共享资金账户详情，示例含产品码、账户与协议关联信息 | 本项目获准产品码、账户绑定与授权范围 |
| EXT-ALIPAY-03 | `alipay.fund.jointaccount.bill.query` | V3 文档标注因公付账单查询 | 是否允许查询个人多人小荷包流水 |
| EXT-ALIPAY-04 | `alipay.fund.jointaccount.sign.query` | 企业签约结果查询，场景码需联系支付宝分配 | 本项目适用场景与签约资格 |
| EXT-ALIPAY-05 | `alipay.fund.jointaccount.school.account.consult` | Java 请求类标注校园小荷包账号咨询 | 校园能力能否用于本项目的亲友共用场景 |
| EXT-ALIPAY-06 | `fund.deposit`、`fund.withdraw`、`fundplan.*` 等共享资金请求类 | 官方 SDK 有相应请求定义 | 完整参数、交互确认、错误码、通知、幂等与开通条件 |
| EXT-ALIPAY-07 | 小荷包“多人”版用户服务协议 | 产品规则涉及创建、成员、支出及账单可见性 | 获准接口能操作的产品版本及规则差异 |

详情查询示例要求应用配置、私钥、支付宝公钥等，并存在账户与授权协议字段。签约查询文档的场景码说明需联系支付宝分配。接入前应取得本项目可用产品的正式说明和授权参数。生成式 SDK 文档中的通用 Authorization 小节需要结合签名配置和产品授权说明解读。[账户详情](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountDetailApi.md)、[签约查询](https://github.com/alipay/alipay-sdk-java-all/blob/master/v3/docs/AlipayFundJointaccountSignApi.md)

## 本地记录与真实资金的对应

一个本地账本可在获准接入后绑定一个已授权的小荷包账户，保存提供方、产品场景、外部账户标识、授权协议引用、绑定状态和同步游标。成员关系及退出规则继续在本地保存，平台成员管理按获准接口和平台规则执行。小荷包用户协议描述了成员可独立使用资金的规则，因此本地审核是否能阻止平台实际支出，需要在正式产品能力中单独核实。[小荷包用户服务协议](https://terms.alipay.com/legal-agreement/terms/suit_bu1_payment_service/suit_bu1_payment_service202009241633_94296.html)

本地 `balance_cents` 按已审核收入减支出计算。未来查询到的平台可用余额另行保存并标注同步时间。已结算记录的单次授权更正改变本地账面金额和结算版本，可能产生负余额；实际资金的退款、转出及余额依平台订单结果核对。原平台流水保留原始金额，账面修订保留更正原因、操作者和关联关系。

流水映射至少保存提供方、外部账户、外部流水编号、方向、原始金额、发生时间、原始内容摘要和形成的本地记录编号。唯一性范围为提供方、外部账户和外部流水编号。平台原始记录与人工修订分别追溯，自动拉取和回调复用金额校验、去重和审核流程。

## 获准后的接入流程

1. 向支付宝确认个人多人小荷包的第三方接入产品及资格，取得实际可用接口、限额、错误码和环境说明。
2. 创建并开通获准产品，配置应用签名与验签信息，完成账户所有者授权，记录所绑定外部账户和权限范围。
3. 首先验证只读账户、余额和流水查询，核对分页、时区、重复流水、历史范围和撤销退款表达。
4. 按实际接口要求发起用户确认的资金操作，保存本地操作编号和外部业务编号，返回后核查最终订单状态。
5. 对回调验签、核对账户和订单、校验金额并去重。超时保留“结果待查”，通过订单查询补偿，依据最终成功结果更新同步状态。
6. 本地数据库先记录待发送或待核查操作，提交后调用外部平台，再由通知或查询补齐结果。成功、失败和待查均应可追踪，重启后继续处理。

这些步骤为后续适配设计。当前程序没有小荷包绑定、余额同步或资金操作入口，现有本地事务测试覆盖邀请、退出、审核和授权更正。

## 验收与文档状态

真实接入验收需要项目获准产品、账户授权、可核对的资金查询及订单结果。须覆盖无权限、重复流水、通知重复与乱序、提交后超时、回调丢失、重启补偿、退款及账面差异。原有 48 项本地自动化测试和本机性能数据分别保留其验收范围。

[需求说明](requirements.md)中与资金有关的条目继续跟踪适用性和开通情况。[组件图](uml/component-diagram.png)用虚线表示尚未实现的资金适配器。原始课程提交及核查前后的记录通过 Git 历史和固定标签保留，见[版本与资料追溯](history.md)。

## 证据与检索范围

官方 Python SDK 快照为 `6bd996603d9bb805030b3bb3ef507603a0755098`，递归目录返回完整，收录 9,914 个请求类。官方 Java SDK 快照为 `d240ec1a721da69d16f3b3d853efc5732c25712f`。本轮核查了相关请求类和 V3 接口说明。浏览器也检查了开放平台 API 中心，站内关键词结果存在宽泛匹配，因此采用能定位到的官方 SDK 与接口说明作为结论依据。

- [官方 Python SDK](https://github.com/alipay/alipay-sdk-python-all/tree/6bd996603d9bb805030b3bb3ef507603a0755098)
- [官方 Java SDK](https://github.com/alipay/alipay-sdk-java-all/tree/d240ec1a721da69d16f3b3d853efc5732c25712f)
- [校园小荷包请求定义](https://github.com/alipay/alipay-sdk-java-all/blob/d240ec1a721da69d16f3b3d853efc5732c25712f/v2/src/main/java/com/alipay/api/request/AlipayFundJointaccountSchoolAccountConsultRequest.java)
- [开放平台 API 中心](https://open.alipay.com/api)


官方 SDK 核查元数据保存在 `evidence/official-sdk-index.json` 与 `evidence/official-java-jointaccount.json`。这些文件记录检索快照，不构成本项目已经取得接入权限的证明。
