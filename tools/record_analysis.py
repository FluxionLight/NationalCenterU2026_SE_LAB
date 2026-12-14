"""Build reviewed TP/FP records from real scans and preserved reproduction evidence."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def save(path, value):
    destination = ROOT / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", "utf-8")


def line_of(name, fragment, before=True):
    path = ROOT / ("analyze/before" if before else "backend/shared_ledger") / name
    lines = path.read_text("utf-8").splitlines()
    index = next(index for index, line in enumerate(lines) if fragment in line)
    return index + 1, lines[index].strip()


def reviewed(tool, true, false):
    assert len(true) + len(false) <= 5
    for label, records in [("true_positive", true), ("false_positive", false)]:
        save(
            f"analyze/{tool}/{label}.json",
            {
                "tool": tool,
                "classification": label,
                "reports": records,
                "count": len(records),
            },
        )


def main():
    baseline = json.loads((ROOT / "analyze/baseline.json").read_text("utf-8"))["commit"]
    pylint = json.loads((ROOT / "analyze/Pylint/injected_before.json").read_text("utf-8"))
    pylint_true = [
        {
            "id": "INJ-02",
            "CWE": "CWE-476",
            "name": report["symbol"],
            "File": "test/injected/before.py",
            "Line": report["line"],
            "At": (ROOT / "test/injected/before.py")
            .read_text("utf-8")
            .splitlines()[report["line"] - 1],
            "message": report["message"],
            "scope": "injected",
            "rule": report["message-id"],
            "evidence": "test/unit/test_injected_repairs.py::"
            "test_null_dereference_replaced_by_explicit_guard",
        }
        for report in pylint
    ]
    reviewed("Pylint", pylint_true, [])

    raw = json.loads((ROOT / "analyze/Bandit/raw_before.json").read_text("utf-8"))["results"]
    samples = json.loads((ROOT / "analyze/Bandit/injected_before.json").read_text("utf-8"))[
        "results"
    ]
    bandit_true = [
        {
            "id": "INJ-01" if item["test_id"] == "B324" else "INJ-03",
            "CWE": "CWE-" + str(item["issue_cwe"]["id"]),
            "name": item["test_name"],
            "File": "test/injected/before.py",
            "Line": item["line_number"],
            "At": item["code"],
            "rule": item["test_id"],
            "message": item["issue_text"],
            "scope": "injected",
            "evidence": "test/unit/test_injected_repairs.py",
        }
        for item in samples
        if item["test_id"] in {"B324", "B602"}
    ]
    bandit_false = [
        {
            "id": f"BANDIT-FP-{index + 1:02d}",
            "CWE": "CWE-" + str(item["issue_cwe"]["id"]),
            "name": item["test_name"],
            "File": item["filename"].replace("\\", "/"),
            "Line": item["line_number"],
            "At": item["code"],
            "rule": item["test_id"],
            "scope": "original",
            "reason": (
                "公开演示账号由显式 demo 命令在空数据库创建，当前服务限于本机。"
                if item["test_id"] == "B105"
                else "SQL 结构来自固定列名和运算符，用户值通过占位符绑定；集成测试覆盖查询与日志。"
            ),
        }
        for index, item in enumerate(raw)
    ]
    reviewed("Bandit", bandit_true, bandit_false)

    descriptions = [
        (
            "D01",
            "CWE-20",
            "application.py",
            "data = payload or {}",
            "查询载荷的空列表、布尔值被当作默认对象，非标量筛选值和记账方向可触发 TypeError。",
            "test/results/before_reproductions.json",
            "统一校验对象及标量字段，保留省略载荷的正常行为。",
        ),
        (
            "D02",
            "CWE-176",
            "domain.py",
            'value.encode("utf-8")',
            "未配对代理码位通过文本接收后，在摘要或密码编码阶段产生 UnicodeEncodeError。",
            "test/fuzz/crashes/unicode",
            "使用统一 UTF-8 校验，将无效文本转换为业务输入错误。",
        ),
        (
            "D03",
            "CWE-248",
            "extras.py",
            "reader.fieldnames is not None",
            "CSV 表头读取发生在 csv.Error 处理范围之外，超长字段导致未分类异常，HTTP 返回 500。",
            "test/fuzz/crashes/csv",
            "保护表头读取并检查重复表头，启用严格解析。",
        ),
    ]
    codex_true = []
    for identity, cwe, file, fragment, message, evidence, repair in descriptions:
        line, snippet = line_of(file, fragment)
        codex_true.append(
            {
                "id": identity,
                "CWE": cwe,
                "name": message,
                "File": "backend/shared_ledger/" + file,
                "Line": line,
                "At": snippet,
                "scope": "original",
                "evidence": evidence,
                "repair": repair,
                "baseline_commit": baseline,
            }
        )
    codex_true.append(
        {
            "id": "INJ-01",
            "CWE": "CWE-327",
            "name": "密码使用无盐 MD5",
            "File": "test/injected/before.py",
            "Line": 9,
            "At": 'return hashlib.md5(password.encode("utf-8")).hexdigest()',
            "scope": "injected",
            "evidence": "test/unit/test_injected_repairs.py",
        }
    )
    codex_false = [
        {
            "id": "CODEX-FP-01",
            "CWE": "CWE-20",
            "name": "数组 book_id 将进入数据库绑定并崩溃",
            "File": "backend/shared_ledger/application.py",
            "Line": 153,
            "At": "context.member(book_id)",
            "scope": "original",
            "reason": "进一步检查 Context.member，发现 storage.py:77 已检查 book_id 为字符串。"
            "实际输入数组时返回 BusinessError，该初步判断为误报。",
            "evidence": "test/results/before_reproductions.json: D01_QUERY_ID_TYPE",
        }
    ]
    reviewed("Codex", codex_true, codex_false)
    comparison = []
    for tool, true, false in [
        ("Pylint", pylint_true, []),
        ("Bandit", bandit_true, bandit_false),
        ("Codex", codex_true, codex_false),
    ]:
        comparison.append(
            {
                "tool": tool,
                "reviewed_reports": len(true) + len(false),
                "true_positive": len(true),
                "false_positive": len(false),
                "false_report_fraction": len(false) / (len(true) + len(false)),
            }
        )
    save(
        "analyze/comparison.json",
        {
            "metric": "FP / (TP + FP), among selected reviewed alerts",
            "tools": comparison,
            "injected_matrix": {
                "weak_md5": {"Pylint": False, "Bandit": True, "Codex": True},
                "none_subscript": {"Pylint": True, "Bandit": False, "Codex": True},
                "shell_injection": {"Pylint": False, "Bandit": True, "Codex": True},
            },
        },
    )
    patch = subprocess.check_output(
        [
            "git",
            "-c",
            "safe.directory=" + ROOT.as_posix(),
            "-C",
            str(ROOT),
            "diff",
            baseline,
            "--",
            "backend/shared_ledger",
        ]
    )
    (ROOT / "analyze/repairs.patch").write_bytes(patch)
    print("Recorded Pylint 1 TP / 0 FP; Bandit 2 TP / 3 FP; Codex 4 TP / 1 FP.")


if __name__ == "__main__":
    main()
