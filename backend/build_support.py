"""Include the separate frontend in distributable backend packages."""

from pathlib import Path

from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parents[1]


class FrontendBuild(build_py):
    """Copy frontend assets into the build output while leaving sources separate."""

    def run(self):
        super().run()
        if self.editable_mode:
            return
        destination = Path(self.build_lib) / "shared_ledger" / "static"
        destination.mkdir(parents=True, exist_ok=True)
        for name in ("index.html", "app.js", "style.css"):
            self.copy_file(str(ROOT / "frontend" / name), str(destination / name))
