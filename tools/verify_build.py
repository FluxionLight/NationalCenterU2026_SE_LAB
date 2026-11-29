"""Verify split source packaging and installed operation outside the repository."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
ENV.pop("PYTHONPATH", None)
LOGS = []


def execute(command, cwd):
    """Collect real command output and fail on a broken build or runtime."""
    result = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", env=ENV, timeout=90,
    )
    LOGS.append(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(LOGS[-1])
    return result.stdout


def compare_assets(path):
    """Require both sides' source files in the assembled executable package."""
    with ZipFile(path) as zipped:
        assert zipped.testzip() is None
        for source in (ROOT / "backend" / "shared_ledger").rglob("*"):
            if source.is_file() and "__pycache__" not in source.parts:
                relative = source.relative_to(ROOT / "backend").as_posix()
                assert zipped.read(relative) == source.read_bytes(), relative
        for name in ("index.html", "app.js", "style.css"):
            assert zipped.read(f"shared_ledger/static/{name}") == (
                ROOT / "frontend" / name
            ).read_bytes(), name


def smoke(command, cwd, database):
    """Exercise a standalone release through its CLI and actual HTTP routes."""
    execute([*command, "--db", str(database), "demo"], cwd)
    integrity = json.loads(execute([*command, "--db", str(database), "check"], cwd))
    assert integrity == {"integrity": "ok", "foreign_key_errors": 0}
    process = subprocess.Popen(
        [*command, "--db", str(database), "serve", "--port", "0"],
        cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", env=ENV,
    )
    try:
        started = process.stdout.readline()
        match = re.search(r"http://127\.0\.0\.1:\d+", started)
        assert match, started
        address = match.group(0)
        resources = {}
        expected = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
        for route, filename in expected.items():
            with urlopen(address + route, timeout=10) as response:
                content = response.read()
                assert response.status == 200
                assert content == (ROOT / "frontend" / filename).read_bytes()
                resources[route] = len(content)
        with urlopen(address + "/health", timeout=10) as response:
            assert json.load(response) == {"status": "ok", "version": "1.0.0"}

        def post(route, data, token=None):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            request = Request(address + route, json.dumps(data).encode(), headers)
            with urlopen(request, timeout=10) as response:
                return json.load(response)

        login = post("/api/login", {"username": "zhou", "password": "Travel2026!"})
        books = post("/api/query", {"name": "books"}, login["token"])
        assert len(books) == 1
        return {"resources_match_frontend": resources, "demo_book_count": 1, "integrity": "ok"}
    finally:
        process.terminate()
        process.communicate(timeout=10)


def main():
    """Rebuild wheel, sdist and zipapp, then verify each distribution boundary."""
    assert not (ROOT / "backend" / "shared_ledger" / "static").exists()
    execute([sys.executable, "-m", "build", "--no-isolation"], ROOT)
    execute([sys.executable, "tasks.py", "zipapp"], ROOT)
    artifacts = sorted((ROOT / "dist").iterdir())
    wheel = next(path for path in artifacts if path.suffix == ".whl")
    sdist = next(path for path in artifacts if path.name.endswith(".tar.gz"))
    archive = next(path for path in artifacts if path.suffix == ".pyz")
    compare_assets(wheel)
    compare_assets(archive)

    with TemporaryDirectory(prefix="shared-ledger-release-") as temporary:
        outside = Path(temporary)
        with tarfile.open(sdist) as source_archive:
            names = source_archive.getnames()
            for suffix in (
                "/backend/shared_ledger/schema.sql", "/backend/tests/test_workflows.py",
                "/frontend/app.js", "/backend/build_support.py", "/run.py",
                "/tools/verify_build.py",
            ):
                assert any(name.endswith(suffix) for name in names), suffix
            assert not any("__pycache__" in name for name in names)
            source_archive.extractall(outside / "source", filter="data")
        extracted = next((outside / "source").iterdir())
        execute(
            [sys.executable, "-m", "build", "--wheel", "--no-isolation",
             "--outdir", str(outside / "rebuilt")], extracted,
        )
        compare_assets(next((outside / "rebuilt").glob("*.whl")))
        execute([sys.executable, "-m", "venv", str(outside / "venv")], outside)
        python = outside / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        execute(
            [str(python), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
            outside,
        )
        installed = smoke([str(python), "-m", "shared_ledger"], outside, outside / "wheel.db")
        portable = smoke([sys.executable, str(archive)], outside, outside / "zipapp.db")
        source = smoke([sys.executable, str(ROOT / "run.py")], outside, outside / "source.db")

    result = {
        "verified_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "distribution": "shared-ledger", "version": "1.0.0",
        "source_layout": {"backend": "backend/shared_ledger", "frontend": "frontend"},
        "artifacts": [
            {"name": path.name, "bytes": path.stat().st_size,
             "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in artifacts
        ],
        "package_files_match_source": True,
        "sdist_rebuilt_outside_source": True,
        "wheel_installed_outside_source": installed,
        "zipapp_run_outside_source": portable,
        "source_launcher_outside_working_directory": source,
    }
    destination = ROOT / "docs" / "verification"
    (destination / "build.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    (destination / "build.txt").write_text("\n".join(LOGS).rstrip() + "\n", encoding="utf-8")
    print("Verified frontend assets, isolated sdist rebuild, wheel, zipapp and source launcher.")


if __name__ == "__main__":
    main()
