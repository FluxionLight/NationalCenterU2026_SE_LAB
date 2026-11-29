"""Run the backend from the repository root without an installation step."""

import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))
    runpy.run_module("shared_ledger", run_name="__main__")
