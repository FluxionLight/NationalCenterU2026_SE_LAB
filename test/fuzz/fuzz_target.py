"""Atheris targets for real application queries, text encoding and CSV ingestion."""

import json
import sys
import tempfile
from pathlib import Path

import atheris

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
with atheris.instrument_imports():
    from shared_ledger.application import Application
    from shared_ledger.demo import DEMO_PASSWORD, seed
    from shared_ledger.domain import BusinessError, digest, text

TARGET = sys.argv.pop(1)
TEMPORARY = tempfile.TemporaryDirectory(prefix="ledger-fuzz-")
APP = Application(Path(TEMPORARY.name) / "fuzz.db")
INFO = seed(APP)
TOKEN = APP.auth.login("zhou", DEMO_PASSWORD)["token"]


@atheris.instrument_func
def test_one_input(data):
    """Business rejections are expected; other exceptions become crash artifacts."""
    try:
        value = data.decode("utf-8")
        if TARGET != "csv":
            value = json.loads(value)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        return
    try:
        if TARGET == "query":
            if isinstance(value, dict):
                APP.query(TOKEN, "entries", {**value, "book_id": INFO["book_id"]})
        elif TARGET == "unicode":
            if isinstance(value, str):
                digest(text(value, "模糊输入", 500, optional=True))
        elif TARGET == "csv":
            if value.strip():
                APP.query(
                    TOKEN,
                    "import_preview",
                    {"book_id": INFO["book_id"], "source": "atheris", "csv": value},
                )
        else:
            raise ValueError("Unknown fuzz target")
    except BusinessError:
        return


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    try:
        atheris.Fuzz()
    finally:
        TEMPORARY.cleanup()
