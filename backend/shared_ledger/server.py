"""Loopback HTTP transport for the local desktop application."""

import json
import logging
import mimetypes
import sqlite3
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlparse

from shared_ledger.domain import BusinessError, public_error, require

LOGGER = logging.getLogger(__name__)
MAX_BODY = 1_000_000
STATIC = files("shared_ledger").joinpath("static")
if not STATIC.is_dir():
    STATIC = Path(__file__).resolve().parents[2] / "frontend"


class LedgerServer(ThreadingHTTPServer):
    """Bind explicitly to loopback and support independent concurrent clients."""

    daemon_threads = True
    request_queue_size = 64

    def __init__(self, application, port=8765):
        super().__init__(("127.0.0.1", port), partial(Handler, application=application))

    @property
    def url(self):
        """Return the actual bound port, including an OS-assigned test port."""
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    """Expose a small allowlisted API and packaged static assets."""

    server_version = "SharedLedger/1.0"

    def __init__(self, *args, application, **kwargs):
        self.application = application
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin,unused-argument
        """Do not place invitation query strings or credentials in access logs."""

    def _origin(self):
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        require(self.headers.get("Host", "") in allowed, "访问主机不受支持", "forbidden", 403)
        origin = self.headers.get("Origin")
        require(
            origin is None or origin in {f"http://{host}" for host in allowed},
            "请求来源不受支持",
            "forbidden",
            403,
        )

    def _headers(self, status, content_type, length):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()

    def _json(self, status, result):
        raw = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(raw))
        self.wfile.write(raw)

    def _error(self, error):
        self._json(error.status, public_error(error))

    def do_GET(self):  # pylint: disable=invalid-name
        """Serve the application shell or an explicit packaged resource."""
        try:
            self._origin()
            path = urlparse(self.path).path
            if path == "/health":
                self._json(200, {"status": "ok", "version": "1.0.0"})
                return
            assets = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
            require(path in assets, "页面不存在", "not_found", 404)
            filename = assets[path]
            raw = (STATIC / filename).read_bytes()
            mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            self._headers(200, f"{mime}; charset=utf-8", len(raw))
            self.wfile.write(raw)
        except BusinessError as error:
            self._error(error)

    def do_POST(self):  # pylint: disable=invalid-name
        """Translate HTTP requests into the same public service used by tests."""
        try:
            self.connection.settimeout(15)
            length = int(self.headers.get("Content-Length", "0"))
            require(0 < length <= MAX_BODY, "请求内容为空或过大", status=413)
            raw = self.rfile.read(length)
            self._origin()
            require(
                self.headers.get("Content-Type", "").split(";")[0] == "application/json",
                "请求需要 application/json",
                status=415,
            )
            data = json.loads(raw.decode("utf-8"))
            require(isinstance(data, dict), "请求必须是 JSON 对象")
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            path = urlparse(self.path).path
            if path == "/api/register":
                result = self.application.auth.register(
                    data.get("username"), data.get("password"), data.get("display_name")
                )
            elif path == "/api/login":
                result = self.application.auth.login(data.get("username"), data.get("password"))
            elif path == "/api/logout":
                result = self.application.auth.logout(token)
            elif path == "/api/query":
                result = self.application.query(token, data.get("name"), data.get("payload"))
            elif path == "/api/command":
                result = self.application.command(
                    token, data.get("action"), data.get("payload"), data.get("request_id")
                )
            else:
                raise BusinessError("接口不存在", "not_found", 404)
            self._json(200, result)
        except BusinessError as error:
            self._error(error)
        except (ValueError, UnicodeDecodeError, TypeError):
            self._error(BusinessError("请求格式错误"))
        except sqlite3.OperationalError:
            LOGGER.exception("Database operation failed")
            self._error(BusinessError("数据库暂时忙碌，请使用原请求重试", "busy", 503))
        except Exception:  # pylint: disable=broad-exception-caught
            LOGGER.exception("Unexpected application error")
            self._error(
                BusinessError(
                    "操作未完成，请刷新或重试", "internal", HTTPStatus.INTERNAL_SERVER_ERROR
                )
            )
