"""Replay the actual Atheris crash files against archived or repaired sources."""

import argparse
import json
import shutil
import subprocess

from run_fuzz import ROOT, command_for, tool_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["before", "after"], required=True)
    args = parser.parse_args()
    if args.phase == "before":
        baseline = ROOT / "tmp/replay-before"
        shutil.copytree(
            ROOT / "backend/shared_ledger",
            baseline / "backend/shared_ledger",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        for path in (ROOT / "analyze/before").glob("*.py"):
            shutil.copy2(path, baseline / "backend/shared_ledger" / path.name)
        harness = baseline / "test/fuzz/fuzz_target.py"
        harness.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "test/fuzz/fuzz_target.py", harness)
    rows = []
    for target in ("query", "unicode", "csv"):
        crash = next((ROOT / "test/fuzz/crashes" / target).glob("crash-*"))
        command = command_for(target)
        if args.phase == "before":
            command[-2] = tool_path(harness)
        result = subprocess.run(
            command + [tool_path(crash), "-runs=1"], cwd=ROOT, capture_output=True, timeout=35
        )
        log = (result.stdout + result.stderr).replace(b"\x00", b"").decode("utf-8", "replace")
        (ROOT / f"test/fuzz/logs/replay-{args.phase}-{target}.txt").write_text(
            log, encoding="utf-8"
        )
        assert (result.returncode != 0) if args.phase == "before" else result.returncode == 0, log
        rows.append(
            {
                "target": target,
                "crash_file": crash.relative_to(ROOT).as_posix(),
                "exit_code": result.returncode,
            }
        )
        print(target, result.returncode, flush=True)
    (ROOT / f"test/results/replay-{args.phase}.json").write_text(
        json.dumps(rows, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
