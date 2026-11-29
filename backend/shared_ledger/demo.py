"""Reproducible sample data created exclusively through public business operations."""

import secrets
from datetime import date

from shared_ledger.domain import identifier

DEMO_PASSWORD = "Travel2026!"


def seed(application) -> dict:
    """Create three users and the 600/450/150 example in an empty database."""
    with application.database.connect() as connection:
        if connection.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise ValueError("演示数据只可初始化到空数据库，请换一个数据库文件")
    profiles = [("zhou", "周晴"), ("lin", "林宁"), ("xuyan", "许言")]
    sessions = {}
    for username, name in profiles:
        application.auth.register(username, DEMO_PASSWORD, name)
        sessions[username] = application.auth.login(username, DEMO_PASSWORD)

    def command(username, action, payload):
        return application.command(sessions[username]["token"], action, payload, identifier())

    book = command("zhou", "book.create", {"name": "周末旅行账本"})
    book_id = book["book_id"]
    members = {"zhou": book["member_id"]}
    for username in ("lin", "xuyan"):
        invite = command("zhou", "invite.create", {"book_id": book_id})
        joined = command(username, "invite.accept", {"token": invite["token"]})
        members[username] = joined["member_id"]
    command(
        "zhou",
        "member.roles",
        {"book_id": book_id, "member_id": members["xuyan"], "roles": ["member", "reviewer"]},
    )
    categories = application.query(sessions["lin"]["token"], "categories", {"book_id": book_id})
    category = {item["name"]: item["id"] for item in categories}

    def entry(kind, value, name, note):
        record = command(
            "lin",
            "entry.create",
            {
                "book_id": book_id,
                "kind": kind,
                "amount": value,
                "category_id": category[name],
                "owner_id": members["lin"] if kind == "income" else members["xuyan"],
                "occurred_on": date.today().isoformat(),
                "note": note,
                "participants": [] if kind == "income" else [members["lin"], members["xuyan"]],
            },
        )
        command(
            "lin",
            "entry.submit",
            {"book_id": book_id, "entry_id": record["entry_id"], "version": 1},
        )
        command(
            "xuyan",
            "entry.review",
            {
                "book_id": book_id,
                "entry_id": record["entry_id"],
                "version": 2,
                "decision": "approve",
            },
        )
        return record["entry_id"]

    income_id = entry("income", "600.00", "共同存入", "旅行共同存入")
    entry("expense", "450.00", "住宿", "民宿预订")
    settlement = command("zhou", "settlement.create", {"book_id": book_id, "name": "旅行经费结算"})
    grant = command(
        "zhou",
        "grant.create",
        {"book_id": book_id, "entry_id": income_id, "version": 3, "grantee_id": members["lin"]},
    )
    command(
        "zhou",
        "budget.create",
        {"book_id": book_id, "month": date.today().isoformat()[:7], "amount": "1000.00"},
    )
    command(
        "zhou",
        "plan.create",
        {
            "book_id": book_id,
            "name": "下一次旅行",
            "amount": "1000.00",
            "start_on": date.today().isoformat(),
            "due_on": "2027-12-31",
        },
    )
    for session in sessions.values():
        application.auth.logout(session["token"])
    return {
        "book_id": book_id,
        "income_id": income_id,
        "grant_id": grant["grant_id"],
        "settlement_id": settlement["settlement_id"],
        "accounts": [name for name, _ in profiles],
        "password": DEMO_PASSWORD,
        "balance_cents": 15000,
        "seed_id": secrets.token_hex(4),
    }
