# 本机 HTTP 接口

默认基址为 `http://127.0.0.1:8765`。接口以 `backend/shared_ledger/` 下的 `server.py` 与 `application.py` 为准，前端位于 `frontend/`，通过同源 JSON 请求访问后端。

## 传输与认证

- POST 请求使用 `Content-Type: application/json`，请求体不超过 1,000,000 字节。
- 登录后的业务接口发送 `Authorization: Bearer <token>`。会话有效期为 12 小时，各标签页独立保存令牌。
- Host 必须为本机服务地址；提供 Origin 时同样检查来源。
- 业务成功返回 JSON 和 HTTP 200。业务错误返回 `error`、`code`；常见状态包括 400、401、403、404、409、413、415 和 503。

| 方法与路径 | 用途 | 请求体 |
| --- | --- | --- |
| GET `/health` | 健康状态与版本 | 无 |
| GET `/`、`/app.js`、`/style.css` | 界面资源 | 无 |
| POST `/api/register` | 注册 | `username`、`password`、`display_name` |
| POST `/api/login` | 登录 | `username`、`password` |
| POST `/api/logout` | 注销当前会话 | `{}` |
| POST `/api/query` | 查询 | `name`、`payload` |
| POST `/api/command` | 写操作 | `action`、`payload`、`request_id` |

## 写操作

`request_id` 为 8 至 128 位字母、数字、下划线或连字符。同一请求重试复用原编号；输入内容变化时使用新编号。除创建账本、接受邀请外，写操作都需要 `payload.book_id` 并检查当前成员资格，具体操作继续核对角色。

| action | 行为 |
| --- | --- |
| `book.create` | 创建账本 |
| `invite.create`、`invite.accept` | 生成或接受单次邀请 |
| `member.roles`、`member.leave` | 设置角色或退出 |
| `category.save` | 新增、重命名或停用类别 |
| `entry.create`、`entry.edit` | 创建或编辑可修改的记录 |
| `entry.submit`、`entry.withdraw` | 提交或撤回 |
| `entry.review` | 普通审核 |
| `correction.request`、`correction.review` | 未结算记录更正或作废申请与审核 |
| `grant.create`、`grant.use` | 发放或使用已结算记录单次授权 |
| `budget.create` | 创建固定月度预算 |
| `plan.create` | 创建共同存钱计划 |
| `import.commit` | 导入已经校验的 CSV 记录为草稿 |
| `settlement.create` | 创建结算快照 |

例如，登录后创建账本：

```json
{
  "action": "book.create",
  "payload": {"name": "共同旅行"},
  "request_id": "create-book-0001"
}
```

金额字段使用十进制文本，例如 `"12.50"`。版本相关请求提交当前版本号。完整参数示例见[业务测试](../backend/tests/test_workflows.py)与[界面调用](../frontend/app.js)，二者调用相同入口。

## 查询

`me` 与 `books` 只需有效会话。其余查询需要 `payload.book_id`；`logs` 等查询进一步检查角色。

| name | 返回内容 |
| --- | --- |
| `me`、`books` | 当前账号、可访问账本 |
| `members`、`categories` | 成员与类别 |
| `entries`、`detail` | 分页账目或指定账目详情 |
| `statistics`、`balance` | 组合统计或账面余额及分摊 |
| `settlements` | 结算历史版本 |
| `budgets`、`plans` | 预算或计划进度 |
| `exit_preview` | 退出影响及候选接任者 |
| `import_preview` | CSV 预校验结果 |
| `logs` | 条件筛选后的操作日志 |
| `workbench` | 当前账本界面所需的汇总数据 |

```json
{
  "name": "entries",
  "payload": {"book_id": "返回的账本标识", "limit": 20, "offset": 0}
}
```

分页使用 `limit`（1 至 200，默认 50）和 `offset`（默认 0）。多个条件取交集。筛选字段及边界校验以 `QueryService.entries` 为准。外部资金接口尚未接入，此处没有小荷包余额或资金操作路由。
