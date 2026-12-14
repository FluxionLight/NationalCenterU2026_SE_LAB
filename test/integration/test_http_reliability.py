"""HTTP regression checks for malformed types, Unicode and CSV parser failures."""

import pytest


@pytest.mark.parametrize("case", ["query", "unicode", "csv"])
def test_http_returns_400_and_remains_healthy(http, case):
    request, app, info, _ = http
    if case == "query":
        route, body = (
            "/api/query",
            {"name": "entries", "payload": {"book_id": info["book_id"], "state": {"x": 1}}},
        )
    elif case == "unicode":
        route, body = "/api/login", {"username": "zhou", "password": "\ud800abcdefg"}
    else:
        route, body = (
            "/api/query",
            {
                "name": "import_preview",
                "payload": {
                    "book_id": info["book_id"],
                    "source": "edge",
                    "csv": "x" * 131073 + ",kind",
                },
            },
        )
    status, error = request(route, body)
    assert status == 400
    assert error["code"] == "invalid"
    assert request("/api/query", {"name": "books"})[0] == 200
    assert app.database.integrity() == {"integrity": "ok", "foreign_key_errors": 0}
