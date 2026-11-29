"""Measure the agreed 1000-record, 20-client workload over real local HTTP."""

import json
import math
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter

from shared_ledger.application import Application
from shared_ledger.domain import encode, identifier, now
from shared_ledger.server import LedgerServer
from shared_ledger.storage import Context


def fixtures(app):
    """Build valid performance-only data; fixture insertion is outside timings."""
    sessions, members = [], []
    for number in range(20):
        username = f"load{number:02d}"
        app.auth.register(username, "LoadTest2026!", f"测试成员{number + 1}")
        sessions.append(app.auth.login(username, "LoadTest2026!"))
    first = sessions[0]
    book = app.command(first["token"], "book.create", {"name": "性能测试账本"}, identifier())
    members.append(book["member_id"])
    for session in sessions[1:]:
        invite = app.command(
            first["token"], "invite.create", {"book_id": book["book_id"]}, identifier()
        )
        member = app.command(
            session["token"], "invite.accept", {"token": invite["token"]}, identifier()
        )
        members.append(member["member_id"])
    categories = app.query(first["token"], "categories", {"book_id": book["book_id"]})
    category = next(item["id"] for item in categories if item["kind"] == "income")
    drafts = []
    with app.database.transaction() as connection:
        for number in range(1000):
            index = number % 20
            data = {
                "kind": "income",
                "cents": 100,
                "category_id": category,
                "owner_id": members[index],
                "occurred_on": date.today().isoformat(),
                "note": "性能专用测试记录",
                "participants": [],
            }
            context = Context(connection, sessions[index]["user_id"])
            entry_id = context.create_entry(
                book["book_id"], members[index], data, state="approved" if number < 900 else "draft"
            )
            if number >= 900:
                drafts.append((index, entry_id))
    return book["book_id"], sessions, drafts


def run() -> dict:
    """Keep failed or incorrect results out of the within-threshold success count."""
    with tempfile.TemporaryDirectory() as temporary:
        app = Application(Path(temporary) / "performance.db")
        book, sessions, drafts = fixtures(app)
        server = LedgerServer(app, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(index, endpoint, payload):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
            started = perf_counter()
            try:
                connection.request(
                    "POST",
                    endpoint,
                    json.dumps(payload),
                    {
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {sessions[index]['token']}",
                    },
                )
                response = connection.getresponse()
                result = json.loads(response.read())
                return perf_counter() - started, response.status, result
            finally:
                connection.close()

        summary = {}
        try:
            for operation, threshold in [("query", 2), ("submit", 2), ("statistics", 5)]:
                jobs = []
                for number in range(100):
                    if operation == "submit":
                        index, entry = drafts[number]
                        jobs.append(
                            (
                                index,
                                "/api/command",
                                {
                                    "action": "entry.submit",
                                    "payload": {"book_id": book, "entry_id": entry, "version": 1},
                                    "request_id": identifier(),
                                },
                            )
                        )
                    else:
                        name = "entries" if operation == "query" else "statistics"
                        jobs.append(
                            (
                                number % 20,
                                "/api/query",
                                {"name": name, "payload": {"book_id": book}},
                            )
                        )
                with ThreadPoolExecutor(max_workers=20) as pool:
                    result = list(pool.map(lambda args: request(*args), jobs))

                def correct(item, operation=operation):
                    _, status, data = item
                    if status != 200:
                        return False
                    if operation == "query":
                        return data.get("total") == 1000
                    if operation == "submit":
                        return data.get("state") == "pending"
                    return data.get("income_cents") == 90000 and data.get("expense_cents") == 0

                times = sorted(item[0] for item in result)
                timely = sum(correct(item) and item[0] <= threshold for item in result)
                summary[operation] = {
                    "requests": len(result),
                    "concurrent_clients": 20,
                    "correct": sum(correct(item) for item in result),
                    "threshold_seconds": threshold,
                    "within_threshold_percent": timely,
                    "p95_ms": round(times[math.ceil(len(times) * 0.95) - 1] * 1000, 2),
                    "maximum_ms": round(max(times) * 1000, 2),
                    "passed": timely >= 95,
                }
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        require_integrity = app.database.integrity()
        assert require_integrity == {"integrity": "ok", "foreign_key_errors": 0}
        return {
            "record_count": 1000,
            "measured_at": now(),
            "transport": "127.0.0.1 HTTP",
            "fixture": "900 笔已审核收入、100 笔待提交草稿，数据准备不计时",
            "integrity": require_integrity,
            "results": summary,
        }


if __name__ == "__main__":
    measured = run()
    print(encode(measured))
    if not all(item["passed"] for item in measured["results"].values()):
        raise SystemExit(1)
