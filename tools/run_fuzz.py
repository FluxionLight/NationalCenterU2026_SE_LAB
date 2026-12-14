"""Run bounded Atheris campaigns and keep crash cases with their actual logs."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("query", "unicode", "csv")


def command_for(target):
    """Use native Python on Linux, or the project's WSL environment on Windows."""
    if os.name != "nt":
        return [sys.executable, str(ROOT / "test/fuzz/fuzz_target.py"), target]
    linux = "/mnt/" + ROOT.drive[0].lower() + ROOT.as_posix()[2:]
    return [
        "wsl",
        "-d",
        "Ubuntu",
        "--exec",
        linux + "/.venv-fuzz/bin/python3",
        linux + "/test/fuzz/fuzz_target.py",
        target,
    ]


def tool_path(path):
    """Translate workspace paths for the Linux child process."""
    path = path.resolve()
    if os.name != "nt":
        return str(path)
    return "/mnt/" + path.drive[0].lower() + path.as_posix()[2:]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["before", "after", "ci"], required=True)
    parser.add_argument("--runs", type=int, default=5000)
    parser.add_argument("--seconds", type=int, default=10)
    args = parser.parse_args()
    logs = ROOT / "test/fuzz/logs"
    logs.mkdir(parents=True, exist_ok=True)
    results = []
    for target in TARGETS:
        corpus = ROOT / "tmp/fuzz" / args.phase / target
        corpus.mkdir(parents=True, exist_ok=True)
        seeds = ROOT / "test/fuzz/seeds" / target
        for path in seeds.iterdir():
            shutil.copy2(path, corpus / path.name)
        crashes = ROOT / "test/fuzz/crashes" / target
        crashes.mkdir(parents=True, exist_ok=True)
        existing = {path.name for path in crashes.glob("crash-*")}
        if args.phase != "before":
            for path in crashes.glob("crash-*"):
                shutil.copy2(path, corpus / path.name)
        options = [
            tool_path(corpus),
            f"-runs={args.runs}",
            f"-max_total_time={args.seconds}",
            "-max_len=180000",
            "-timeout=3",
            "-rss_limit_mb=1024",
            "-seed=241220151",
            "-artifact_prefix=" + tool_path(crashes) + "/",
        ]
        command = command_for(target) + options
        completed = subprocess.run(
            command, cwd=ROOT, capture_output=True, timeout=args.seconds + 35
        )
        output = (
            (completed.stdout + completed.stderr).replace(b"\x00", b"").decode("utf-8", "replace")
        )
        (logs / f"{args.phase}-{target}.txt").write_text(output, encoding="utf-8")
        artifacts = [
            {
                "file": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path in sorted(crashes.glob("crash-*"))
        ]
        result = {
            "target": target,
            "exit_code": completed.returncode,
            "command": command,
            "crash_artifacts": artifacts,
            "corpus_files_after": len(list(corpus.iterdir())),
            "new_crash_files": [
                item["file"] for item in artifacts if Path(item["file"]).name not in existing
            ],
        }
        results.append(result)
        if args.phase == "before":
            assert completed.returncode != 0 and artifacts, output[-4000:]
        else:
            assert completed.returncode == 0, output[-4000:]
        print(
            target, "exit", completed.returncode, "retained reproducers", len(artifacts), flush=True
        )
    destination = ROOT / "test/results" / f"fuzz-{args.phase}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            {
                "tool": "Atheris 3.1.0",
                "phase": args.phase,
                "measured_at": datetime.now(UTC).isoformat(),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
