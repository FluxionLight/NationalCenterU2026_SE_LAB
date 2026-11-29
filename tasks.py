"""Reproducible source counting and standard-library executable archive building."""

import argparse
import ast
import json
import shutil
import subprocess
import sys
import tempfile
import tokenize
import zipapp
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"


def source_count() -> dict:
    """Count production Python only, excluding comments, blanks and docstrings."""
    files = []
    for path in sorted((BACKEND / "shared_ledger").rglob("*.py")):
        content = path.read_text(encoding="utf-8")
        physical = content.splitlines()
        ignored = set()
        for node in ast.walk(ast.parse(content)):
            if (
                isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and node.body
                and isinstance(node.body[0], ast.Expr)
            ):
                value = node.body[0].value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    ignored.update(range(node.body[0].lineno, node.body[0].end_lineno + 1))
        meaningful = set()
        for token in tokenize.generate_tokens(StringIO(content).readline):
            if token.type not in {
                tokenize.COMMENT,
                tokenize.NL,
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.DEDENT,
                tokenize.ENDMARKER,
            }:
                meaningful.update(range(token.start[0], token.end[0] + 1))
        count = sum(
            bool(line.strip()) and number in meaningful and number not in ignored
            for number, line in enumerate(physical, 1)
        )
        files.append(
            {
                "file": path.relative_to(ROOT).as_posix(),
                "physical": len(physical),
                "code_lines": count,
            }
        )
    return {
        "files": files,
        "physical": sum(item["physical"] for item in files),
        "code_lines": sum(item["code_lines"] for item in files),
        "rule": "仅生产 Python，剔除空行、注释和文档字符串；测试与 GUI 静态资源未计入",
    }


def archive() -> Path:
    """Bundle only the import package and its resources into a runnable zipapp."""
    destination = ROOT / "dist" / "shared-ledger.pyz"
    destination.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        staging = Path(temporary)
        shutil.copytree(
            BACKEND / "shared_ledger",
            staging / "shared_ledger",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        assets = staging / "shared_ledger" / "static"
        assets.mkdir()
        for name in ("index.html", "app.js", "style.css"):
            shutil.copy2(ROOT / "frontend" / name, assets / name)
        zipapp.create_archive(staging, destination, main="shared_ledger.cli:main", compressed=True)
    return destination


def main():
    """Print machine-readable counts or create a launchable archive."""
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["count", "zipapp", "test"])
    choice = parser.parse_args().task
    if choice == "count":
        print(json.dumps(source_count(), ensure_ascii=False, indent=2))
    elif choice == "zipapp":
        print(archive())
    else:
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=BACKEND,
            check=False,
        )
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
