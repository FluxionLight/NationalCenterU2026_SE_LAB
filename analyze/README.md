# 分析记录

本轮使用 Pylint 4.1.4、当前 Codex 会话和 Bandit 1.9.4。依据实验中允许的替代方案，以第二种静态分析工具 Bandit 承担第三类分析。分析对象是 Python 的 HTTP、SQLite 和文件导入路径；本轮直接核对实际代码的类型与安全问题。

每种工具目录内保留 `true_positive.json` 和 `false_positive.json`，空列表表示本轮精选报告中没有该类结果。每个工具最多精选五条，`comparison.json` 中的误报比例为精选报告内 FP/(TP+FP)，用于比较本次结果。

`Pylint/raw_before.json` 和 `Bandit/raw_before.json` 是修复前业务源码的实际扫描；`injected_before.json`、`injected_after.json` 针对隔离目录 `test/injected` 的植入样例。MD5、空对象下标和 shell 拼接三个样例与正常应用分开。`Codex/prompt.txt`、`findings.md` 保存本轮分析指令、发现和复核过程。

`baseline.json` 保存修复前提交及业务源文件哈希。`before` 只保存修改过的五个原始文件，用于崩溃重放；`repairs.patch` 保存这五个文件的统一差异。当前业务代码位于 `backend/shared_ledger`。

Bandit 的三个业务告警经核对后记为误报：固定演示密码只用于显式初始化空的本地演示库；两处 SQL 的结构片段来自程序内固定列及运算符，用户值通过参数绑定传入。`reviewed_baseline.json` 精确记录规则、文件及代码上下文指纹。CI 仍运行全部 Bandit 规则，任何未核对的新告警都会使检查失败。
