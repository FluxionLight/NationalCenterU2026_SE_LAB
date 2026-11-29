"""Command-line entry point for initialization, demonstration and local serving."""

import argparse
import json
import logging
import sys
import webbrowser
from pathlib import Path

from shared_ledger import __version__
from shared_ledger.application import Application
from shared_ledger.demo import seed
from shared_ledger.server import LedgerServer


def parser() -> argparse.ArgumentParser:
    """Keep launch instructions identical for source, installed wheel and zipapp."""
    command = argparse.ArgumentParser(description="多人共享记账系统")
    command.add_argument("--version", action="version", version=__version__)
    command.add_argument(
        "--db", default=str(Path.home() / ".shared-ledger" / "ledger.db"), help="SQLite 数据库路径"
    )
    subcommands = command.add_subparsers(dest="operation")
    serve = subcommands.add_parser("serve", help="启动本机图形界面")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="启动后打开浏览器")
    subcommands.add_parser("demo", help="在空数据库初始化演示账号及账目")
    subcommands.add_parser("check", help="检查数据库完整性")
    return command


def main(argv=None):
    """Run an explicit command and close the HTTP socket on interruption."""
    arguments = parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    operation = arguments.operation or "serve"
    application = Application(arguments.db)
    if operation == "demo":
        try:
            result = seed(application)
        except ValueError as error:
            parser().error(str(error))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if operation == "check":
        result = application.database.integrity()
        print(json.dumps(result, ensure_ascii=False))
        if result != {"integrity": "ok", "foreign_key_errors": 0}:
            sys.exit(1)
        return
    port = getattr(arguments, "port", 8765)
    if not 0 <= port <= 65535:
        parser().error("端口必须在 0 至 65535 之间")
    try:
        server = LedgerServer(application, port)
    except OSError as error:
        parser().error(f"启动失败，请检查端口是否占用。{error}")
    print(f"共享记账已启动  {server.url}", flush=True)
    print(f"数据库  {application.database.path}", flush=True)
    print("按 Ctrl+C 停止。邀请链接供访问同一本机服务的用户使用。", flush=True)
    if getattr(arguments, "open", False):
        webbrowser.open(server.url)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
