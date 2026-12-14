# 本轮模型分析记录

分析工具为当前 Codex 会话，按 prompt.txt 的范围分段阅读代码，再结合原始版本复现。

## D01 查询和方向字段的类型

`Application.query` 使用 `payload or {}`，空列表、False、0 和空字符串会被转换为默认对象。非空字典形式的 state 到达枚举集合检查时产生 TypeError，`revision_input` 对列表形式的 kind 也会产生 TypeError。统一在调用前检查对象及字段类型，可将这些输入转换为稳定的业务错误。

## D02 Unicode 编码

文本函数接收未配对代理码位后，后续摘要、SQLite 绑定或密码编码可能产生 UnicodeEncodeError。复现输入为 JSON 字符串 `"\ud800"` 及包含该字符的密码。修复时共用 UTF-8 校验，并在摘要、文本和密码入口调用。

## D03 CSV 表头

`reader.fieldnames` 在迭代的 csv.Error 处理范围之外读取。字段超过默认限制时，解析器在此处抛出异常，HTTP 入口返回 500。将表头读取放入解析错误处理范围，并校验表头重复和数据列数。

## CODEX-FP-01 初步判断的复核

最初怀疑数组 book_id 会到达 SQLite 绑定。进一步阅读 Context.member 后，发现其中已有字符串检查；实际运行返回 BusinessError。该项记为误报，原检查得以保留。

## 植入样例观察

无盐 MD5 可用于快速枚举密码，改为随机盐与既有 PBKDF2 函数。None 记录在取 amount 时抛出 TypeError，增加显式数据检查。shell=True 会解释输入中的连接符，改为参数列表后按文字传递。三项均在隔离样例中执行，应用程序继续从 backend 加载业务代码。

TP/FP 表精选五条：D01、D02、D03、无盐 MD5 为 TP，数组 book_id 的初步判断为 FP。其余两项植入观察保存在对照矩阵和对应测试中。
