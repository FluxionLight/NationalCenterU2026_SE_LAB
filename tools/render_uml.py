"""Render the canonical UML sources using an explicitly supplied PlantUML JAR."""

import argparse
import subprocess
from pathlib import Path


def main():
    """Keep downloaded rendering tools outside the tracked source tree."""
    parser = argparse.ArgumentParser(description="渲染 docs/uml 下的 PlantUML")
    parser.add_argument("jar", type=Path, help="PlantUML JAR 路径")
    arguments = parser.parse_args()
    jar = arguments.jar.resolve()
    if not jar.is_file():
        parser.error("指定的 PlantUML JAR 不存在")
    root = Path(__file__).resolve().parents[1]
    sources = sorted((root / "docs" / "uml").glob("*.puml"))
    subprocess.run(
        [
            "java", "-Djava.awt.headless=true", "-jar", str(jar),
            "-charset", "UTF-8", "-failfast2", "-tpng",
            *(str(source) for source in sources),
        ],
        check=True,
    )
    print(f"已渲染 {len(sources)} 张 UML 到 docs/uml")


if __name__ == "__main__":
    main()
