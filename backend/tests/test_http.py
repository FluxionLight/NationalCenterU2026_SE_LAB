"""Verify normal browser transport, authentication and malformed HTTP requests."""

import json
import threading
import unittest
from http.client import HTTPConnection

from test_workflows import LedgerCase

from shared_ledger.domain import identifier
from shared_ledger.server import LedgerServer


class HttpTests(LedgerCase):
    """Run against a real ephemeral loopback server with production handlers."""

    def setUp(self):
        super().setUp()
        self.server = LedgerServer(self.app, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        super().tearDown()

    def request(self, method, path, payload=None, *, user="lin", headers=None, raw=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        options = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.tokens[user]}",
        }
        options.update(headers or {})
        body = (
            raw
            if raw is not None
            else (json.dumps(payload).encode() if payload is not None else None)
        )
        try:
            connection.request(method, path, body, options)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_static_and_packaged_resources(self):
        for path, fragment in [
            ("/", b'lang="zh-CN"'),
            ("/app.js", b"entryDetail"),
            ("/style.css", b".sidebar"),
        ]:
            with self.subTest(path=path):
                status, headers, content = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(fragment, content)
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_health_and_missing_routes(self):
        self.assertEqual(json.loads(self.request("GET", "/health")[2])["status"], "ok")
        self.assertEqual(self.request("GET", "/../schema.sql")[0], 404)
        self.assertEqual(self.request("POST", "/api/not-found", {})[0], 404)

    def test_http_login_and_logout(self):
        status, _, raw = self.request(
            "POST", "/api/login", {"username": "lin", "password": "TestPassword!"}
        )
        self.assertEqual(status, 200)
        session = json.loads(raw)
        auth = {"Authorization": f"Bearer {session['token']}"}
        self.assertEqual(
            self.request("POST", "/api/query", {"name": "books"}, headers=auth)[0], 200
        )
        self.request("POST", "/api/logout", {}, headers=auth)
        self.assertEqual(
            self.request("POST", "/api/query", {"name": "books"}, headers=auth)[0], 401
        )

    def test_request_replay_over_http(self):
        request = {
            "action": "entry.create",
            "payload": {"book_id": self.book, "kind": "income"},
            "request_id": identifier(),
        }
        first = self.request("POST", "/api/command", request)
        second = self.request("POST", "/api/command", request)
        self.assertEqual(first[0], 200)
        self.assertEqual(first[2], second[2])
        self.assertEqual(self.query("entries")["total"], 1)

    def test_forbidden_origin_and_host(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "attacker.example"})[0], 403)
        self.assertEqual(
            self.request(
                "POST",
                "/api/query",
                {"name": "books"},
                headers={"Origin": "https://attacker.example"},
            )[0],
            403,
        )

    def test_bad_input_returns_business_response(self):
        for body in (b"{", b"[]", b"null", b"\xff"):
            with self.subTest(body=body):
                self.assertEqual(self.request("POST", "/api/query", raw=body)[0], 400)
        self.assertEqual(
            self.request("POST", "/api/query", {}, headers={"Content-Type": "text/plain"})[0], 415
        )
        self.assertEqual(
            self.request("POST", "/api/query", headers={"Content-Length": "1000001"})[0],
            413,
        )

    def test_unauthorized_and_old_version(self):
        denied = self.request(
            "POST",
            "/api/query",
            {"name": "balance", "payload": {"book_id": self.book}},
            user="guest",
        )
        self.assertEqual(denied[0], 403)
        entry = self.create()
        self.command("entry.submit", {"entry_id": entry, "version": 1})
        status, _, body = self.request(
            "POST",
            "/api/command",
            {
                "action": "entry.withdraw",
                "request_id": identifier(),
                "payload": {"book_id": self.book, "entry_id": entry, "version": 1},
            },
        )
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(body)["code"], "conflict")


if __name__ == "__main__":
    unittest.main()
