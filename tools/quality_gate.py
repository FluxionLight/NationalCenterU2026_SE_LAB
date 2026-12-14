"""Run static checks and reject security findings outside the reviewed baseline."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(item):
    """Match both rule and code context, independently of platform path separators."""
    code = re.sub(r"(?m)^\d+\s", "", item["code"])
    code = re.sub(r"\s+", "", code)
    filename = item["filename"].replace("\\", "/").removeprefix("./")
    material = f"{filename}|{item['test_id']}|{code}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def main():
    results = ROOT / "test/results"
    results.mkdir(parents=True, exist_ok=True)
    commands = [
        ["-m", "ruff", "check", "backend", "test", "tools", "run.py", "tasks.py"],
        [
            "-m",
            "pylint",
            "backend/shared_ledger",
            "--persistent=n",
            "--output-format=json",
            "--output=" + str(results / "pylint-current.json"),
        ],
        [
            "-m",
            "bandit",
            "-r",
            "backend/shared_ledger",
            "-f",
            "json",
            "--exit-zero",
            "-o",
            str(results / "bandit-current.json"),
        ],
    ]
    for command in commands:
        subprocess.run([sys.executable, *command], cwd=ROOT, check=True)
    accepted = json.loads((ROOT / "analyze/Bandit/reviewed_baseline.json").read_text("utf-8"))
    allowed = {entry["fingerprint"] for entry in accepted}
    report = json.loads((results / "bandit-current.json").read_text("utf-8"))
    unexpected = [item for item in report["results"] if fingerprint(item) not in allowed]
    summary = {
        "reported": len(report["results"]),
        "reviewed": len(report["results"]) - len(unexpected),
        "unexpected": len(unexpected),
    }
    (results / "security-gate.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    assert not unexpected, unexpected
    print(f"Security gate: {summary['reviewed']} reviewed findings; 0 unexpected findings.")


if __name__ == "__main__":
    main()
