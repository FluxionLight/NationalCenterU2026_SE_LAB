"""One top-down group joining real HTTP, auth, ledger services and SQLite."""

import json
from pathlib import Path

from shared_ledger.domain import identifier


def test_nine_module_ledger_flow(http):
    """Run invitation, review, correction, settlement, import and member exit together."""
    request, app, info, tokens = http
    book = info["book_id"]
    trace = []

    def command(action, payload, user="zhou", token=None, request_id=None):
        data = payload if action == "invite.accept" else {"book_id": book, **payload}
        status, result = request(
            "/api/command",
            {
                "action": action,
                "payload": data,
                "request_id": request_id or identifier(),
            },
            user,
            token,
        )
        assert status == 200, result
        trace.append({"operation": action, "http_status": status})
        return result

    def query(name, user="zhou", token=None):
        status, result = request(
            "/api/query", {"name": name, "payload": {"book_id": book}}, user, token
        )
        assert status == 200, result
        trace.append({"operation": name, "http_status": status})
        return result

    # Authentication, membership and the single-use invitation cross the real API.
    status, guest = request(
        "/api/register",
        {
            "username": "integration_guest",
            "password": "Integration2026!",
            "display_name": "集成访客",
        },
    )
    assert status == 200 and guest["username"] == "integration_guest"
    status, guest = request(
        "/api/login",
        {
            "username": "integration_guest",
            "password": "Integration2026!",
        },
    )
    assert status == 200
    invitation = command("invite.create", {})
    command("invite.accept", {"token": invitation["token"]}, token=guest["token"])
    assert len(query("books", token=guest["token"])) == 1

    # Create and independently review an income of 50.00.
    categories = query("categories")
    income_category = next(item["id"] for item in categories if item["kind"] == "income")
    members = query("members")
    owner = next(item["id"] for item in members if item["username"] == "lin")
    record = command(
        "entry.create",
        {
            "kind": "income",
            "amount": "50.00",
            "category_id": income_category,
            "owner_id": owner,
            "occurred_on": "2026-12-14",
            "note": "集成收入",
            "participants": [],
        },
        user="lin",
    )
    command("entry.submit", {"entry_id": record["entry_id"], "version": 1}, user="lin")
    command(
        "entry.review",
        {"entry_id": record["entry_id"], "version": 2, "decision": "approve"},
        user="xuyan",
    )
    assert query("balance")["balance_cents"] == 20000

    # A seeded settled income moves 600 -> 400 and refreshes earlier settlements.
    command(
        "grant.use",
        {
            "entry_id": info["income_id"],
            "grant_id": info["grant_id"],
            "version": 3,
            "amount": "400.00",
            "reason": "集成更正",
        },
        user="lin",
    )
    assert query("balance")["balance_cents"] == 0
    settlement = command("settlement.create", {"name": "集成结算"})
    assert settlement["settlement_id"]
    assert len(query("settlements")) == 2
    command("budget.create", {"month": "2027-01", "amount": "100.00"})
    command(
        "plan.create",
        {"name": "集成目标", "amount": "1000.00", "start_on": "2026-01-01", "due_on": "2027-12-31"},
    )
    assert any(plan["progress_cents"] == 45000 for plan in query("plans"))

    # CSV import shares validation, idempotency and draft accounting.
    data = {
        "source": "integration",
        "consent": True,
        "csv": "source_id,kind,amount,category,date,note\n"
        "case-001,income,3.50,共同存入,2026-12-14,集成导入",
    }
    operation_id = identifier()
    imported = command("import.commit", data, user="lin", request_id=operation_id)
    repeated = command("import.commit", data, user="lin", request_id=operation_id)
    assert imported == repeated and imported["imported"] == 1
    assert query("entries")["total"] == 4
    statistics = query("statistics")
    assert statistics["income_cents"] == statistics["expense_cents"] == 45000
    command("member.leave", {}, token=guest["token"])
    denied, _ = request(
        "/api/query", {"name": "balance", "payload": {"book_id": book}}, token=guest["token"]
    )
    assert denied == 403
    assert any(not item["active"] for item in query("members"))
    assert query("logs")["items"]
    assert app.database.integrity() == {"integrity": "ok", "foreign_key_errors": 0}

    output = Path(__file__).resolve().parents[1] / "results/integration-trace.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "method": "top-down through real HTTP; no service stubs",
                "modules": [
                    "server",
                    "auth",
                    "application",
                    "members",
                    "entries",
                    "reporting",
                    "extras",
                    "storage",
                    "domain",
                ],
                "operations": trace,
                "final_balance_cents": 0,
                "effective_income_cents": 45000,
                "effective_expense_cents": 45000,
                "entries_including_drafts": 4,
                "left_member_access_status": denied,
                "database_integrity": "ok",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
