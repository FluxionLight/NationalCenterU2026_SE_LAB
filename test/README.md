# 测试与复现

在仓库根目录执行命令。使用 Python 3.11 或以上安装 `requirements-dev.txt`。

```text
python -m pytest --junitxml=test/results/current-tests.xml --cov=shared_ledger --cov-branch
python -m pytest test/unit --cov=shared_ledger.domain --cov-branch --cov-fail-under=80
python -m pytest test/integration -v
python tools/quality_gate.py
```

`backend/tests` 保留原有 48 项业务与 HTTP 测试。`unit` 新增 73 项边界、属性和修复回归测试，`integration` 包含 4 项真实 HTTP 测试。属性测试每项运行 100 个可重复生成的例子；这些例子不另计入 125 项测试数量。

## 模糊测试

本轮实际环境为 WSL Ubuntu、Python 3.14.4、Atheris 3.1.0。在 Linux 上使用 Python 3.14 创建虚拟环境并安装开发依赖后执行：

```text
python tools/run_fuzz.py --phase after --runs 5000 --seconds 10
python tools/replay_crashes.py --phase before
python tools/replay_crashes.py --phase after
```

Windows 上的运行器调用 WSL Ubuntu 中项目下的 `.venv-fuzz/bin/python3`。先在 WSL 中执行 `python3 -m venv .venv-fuzz`，随后用该环境安装 Atheris。普通 pytest 不需要 WSL。GitHub Actions 的 Linux Python 3.14 任务直接运行 Atheris。

`fuzz/seeds` 保存起始语料，`fuzz/crashes` 保存 Atheris 真正产生的三个崩溃文件，`fuzz/logs` 保存原始输出。原始 CSV 语料的首轮 5000 次运行未崩溃，随后加入超过标准库字段上限的边界语料，得到 CSV 崩溃。查询和 Unicode 语料同样含明确边界值。结果属于带边界种子的覆盖引导模糊测试。

`replay_crashes.py --phase before` 复制当前业务包，并用 `analyze/before` 中的五个原始文件还原修复前版本，随后直接重放三个原始崩溃文件；修复后使用相同文件回放。旧版复现的非零返回码为预期结果，脚本自身在确认复现后正常退出。

## 结果目录

- `results/unit*`：73 项单元测试及子功能覆盖率。
- `results/all*`：125 项完整测试及全项目覆盖率。
- `results/regressions-before*`、`regressions-after*`：同一组 20 项回归的前后结果。
- `results/integration-trace.json`：跨九个模块的实际 HTTP 调用结果与数据库一致性检查。
- `results/fuzz-*.json`、`replay-*.json`：模糊运行与原始崩溃回放结果。

旧版崩溃文件会一直保留，所以 `crash_artifacts` 表示保留的复现样本，不能据此判断修复后产生了新崩溃；新一轮结果中的 `new_crash_files` 与退出码用于判断本轮结果。

提交包的 `project` 是可直接运行的源码副本，内含同一套测试与分析配置；包顶层的 `test`、`analyze` 按实验要求单独列出测试材料和分析记录。两处同名材料来自同一源文件。
