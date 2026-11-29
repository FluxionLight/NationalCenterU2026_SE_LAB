"""Exact ledger calculations, traceable settlements and filtered read models."""

import json

from shared_ledger.domain import (
    EntryState,
    Role,
    day,
    encode,
    equal_shares,
    identifier,
    integer,
    money,
    now,
    require,
    text,
)
from shared_ledger.storage import active_entries, rows


def calculation(context, book_id: str, entry_ids=None) -> dict:
    """Compute totals from one coherent set of latest approved revisions."""
    members = rows(
        context.db,
        """
        SELECT m.id,m.active,u.display_name FROM members m JOIN users u ON u.id=m.user_id
        WHERE m.book_id=? ORDER BY m.id
        """,
        (book_id,),
    )
    totals = {
        member["id"]: {
            "member_id": member["id"],
            "name": member["display_name"],
            "active": bool(member["active"]),
            "income_cents": 0,
            "paid_cents": 0,
            "share_cents": 0,
            "net_cents": 0,
        }
        for member in members
    }
    income, expense = 0, 0
    evidence = []
    for entry in active_entries(context, book_id, entry_ids):
        cents = entry["cents"]
        owner = totals[entry["owner_id"]]
        shares = {}
        if entry["kind"] == "income":
            income += cents
            owner["income_cents"] += cents
        else:
            expense += cents
            owner["paid_cents"] += cents
            shares = equal_shares(cents, entry["participants"])
            for member_id, share in shares.items():
                totals[member_id]["share_cents"] += share
        evidence.append(
            {
                "entry_id": entry["id"],
                "revision": entry["revision"],
                "kind": entry["kind"],
                "cents": cents,
                "shares": shares,
            }
        )
    for member in totals.values():
        member["net_cents"] = member["income_cents"] - member["share_cents"]
    require(sum(item["share_cents"] for item in totals.values()) == expense, "分摊合计不一致")
    return {
        "income_cents": income,
        "expense_cents": expense,
        "balance_cents": income - expense,
        "members": list(totals.values()),
        "entries": evidence,
        "rule": "equal_cent_remainder",
    }


def refresh_settlements(context, entry_id: str, reason: str):
    """Append versions only for settlements affected by a settled correction."""
    settlements = rows(
        context.db,
        """
        SELECT s.* FROM settlements s JOIN settlement_entries se ON se.settlement_id=s.id
        WHERE se.entry_id=?
        """,
        (entry_id,),
    )
    for settlement in settlements:
        selected = [
            row[0]
            for row in context.db.execute(
                "SELECT entry_id FROM settlement_entries WHERE settlement_id=?",
                (settlement["id"],),
            )
        ]
        snapshot = calculation(context, settlement["book_id"], selected)
        version = settlement["version"] + 1
        context.db.execute(
            "UPDATE settlements SET version=? WHERE id=?", (version, settlement["id"])
        )
        context.db.execute(
            "INSERT INTO settlement_versions VALUES(?,?,?,?,?)",
            (settlement["id"], version, encode(snapshot), reason, now()),
        )


class QueryService:
    """Provide authorized, bounded lists and reproducible aggregate results."""

    def __init__(self, context):
        self.ctx = context

    def books(self) -> list[dict]:
        """List only ledgers for which the user is currently a member."""
        result = rows(
            self.ctx.db,
            """
            SELECT b.*,m.id AS member_id,m.roles FROM books b JOIN members m ON m.book_id=b.id
            WHERE m.user_id=? AND m.active=1 ORDER BY b.created_at,b.id
            """,
            (self.ctx.user_id,),
        )
        for item in result:
            item["roles"] = json.loads(item["roles"])
        return result

    def members(self, book_id: str) -> list[dict]:
        """Include inactive members for historical attribution."""
        self.ctx.member(book_id)
        result = rows(
            self.ctx.db,
            """
            SELECT m.*,u.display_name,u.username FROM members m JOIN users u ON u.id=m.user_id
            WHERE m.book_id=? ORDER BY m.active DESC,m.joined_at,m.id
            """,
            (book_id,),
        )
        for item in result:
            item["roles"] = json.loads(item["roles"])
        return result

    def categories(self, book_id: str) -> list[dict]:
        """Return active and historical categories without deleting referenced IDs."""
        self.ctx.member(book_id)
        return rows(
            self.ctx.db, "SELECT * FROM categories WHERE book_id=? ORDER BY kind,name", (book_id,)
        )

    def entries(self, book_id: str, filters: dict) -> dict:
        """Intersect filters and paginate without broadening an empty result."""
        self.ctx.member(book_id)
        clauses = ["e.book_id=?"]
        parameters = [book_id]
        for key, column in {
            "category_id": "r.category_id",
            "owner_id": "r.owner_id",
            "state": "e.state",
            "kind": "e.kind",
        }.items():
            if filters.get(key):
                if key == "state":
                    require(filters[key] in {item.value for item in EntryState}, "审核状态无效")
                if key == "kind":
                    require(filters[key] in ("income", "expense"), "收支方向无效")
                clauses.append(f"{column}=?")
                parameters.append(filters[key])
        start = day(filters["start"]) if filters.get("start") else None
        end = day(filters["end"]) if filters.get("end") else None
        require(not start or not end or start <= end, "开始日期不能晚于结束日期")
        minimum = money(filters["minimum"]) if filters.get("minimum") else None
        maximum = money(filters["maximum"]) if filters.get("maximum") else None
        require(minimum is None or maximum is None or minimum <= maximum, "金额区间上下限颠倒")
        for column, operator, value in [
            ("r.occurred_on", ">=", start),
            ("r.occurred_on", "<=", end),
            ("r.cents", ">=", minimum),
            ("r.cents", "<=", maximum),
        ]:
            if value is not None:
                clauses.append(f"{column}{operator}?")
                parameters.append(value)
        base = """
            FROM entries e JOIN revisions r ON r.entry_id=e.id AND r.number=e.revision
            LEFT JOIN categories c ON c.id=r.category_id
            LEFT JOIN members m ON m.id=r.owner_id LEFT JOIN users u ON u.id=m.user_id
            WHERE """ + " AND ".join(clauses)
        count = self.ctx.db.execute("SELECT COUNT(*) " + base, parameters).fetchone()[0]
        limit = integer(filters.get("limit", 50), "每页条数", 1, 200)
        offset = integer(filters.get("offset", 0), "偏移量", 0, 1_000_000)
        result = rows(
            self.ctx.db,
            """
            SELECT e.*,r.cents,r.category_id,r.owner_id,r.occurred_on,r.note,r.participants,
                   c.name AS category_name,u.display_name AS owner_name,
                   EXISTS(SELECT 1 FROM settlement_entries se WHERE se.entry_id=e.id) AS settled
            """
            + base
            + " ORDER BY e.created_at DESC,e.id LIMIT ? OFFSET ?",
            (*parameters, limit, offset),
        )
        for item in result:
            item["participants"] = json.loads(item["participants"])
        return {"items": result, "total": count, "limit": limit, "offset": offset}

    def detail(self, book_id: str, entry_id: str) -> dict:
        """Return revisions, decisions, grants and applications for an entry."""
        entry = self.ctx.entry(book_id, entry_id)
        result = dict(entry)
        result["revisions"] = rows(
            self.ctx.db, "SELECT * FROM revisions WHERE entry_id=? ORDER BY number", (entry_id,)
        )
        for revision in result["revisions"]:
            revision["participants"] = json.loads(revision["participants"])
        result["reviews"] = rows(
            self.ctx.db, "SELECT * FROM reviews WHERE entry_id=? ORDER BY created_at", (entry_id,)
        )
        result["grants"] = rows(
            self.ctx.db, "SELECT * FROM grants WHERE entry_id=? ORDER BY created_at", (entry_id,)
        )
        result["applications"] = rows(
            self.ctx.db,
            "SELECT * FROM applications WHERE entry_id=? ORDER BY created_at",
            (entry_id,),
        )
        return result

    def statistics(self, book_id: str, filters: dict) -> dict:
        """Group effective revisions by category and attributed member."""
        self.ctx.member(book_id)
        start = day(filters["start"]) if filters.get("start") else None
        end = day(filters["end"]) if filters.get("end") else None
        require(not start or not end or start <= end, "开始日期不能晚于结束日期")
        categories = {item["id"]: item["name"] for item in self.categories(book_id)}
        members = {item["id"]: item["display_name"] for item in self.members(book_id)}
        grouped = {"categories": {}, "members": {}}
        totals = {"income_cents": 0, "expense_cents": 0}
        for entry in active_entries(self.ctx, book_id):
            if (start and entry["occurred_on"] < start) or (end and entry["occurred_on"] > end):
                continue
            key = f"{entry['kind']}_cents"
            totals[key] += entry["cents"]
            for group, field, labels in [
                ("categories", "category_id", categories),
                ("members", "owner_id", members),
            ]:
                identity = entry[field]
                item = grouped[group].setdefault(
                    identity,
                    {
                        "id": identity,
                        "name": labels[identity],
                        "income_cents": 0,
                        "expense_cents": 0,
                    },
                )
                item[key] += entry["cents"]
        return {
            **totals,
            "balance_cents": totals["income_cents"] - totals["expense_cents"],
            **{key: list(value.values()) for key, value in grouped.items()},
        }

    def logs(self, book_id: str, filters: dict) -> dict:
        """Allow administrators and reviewers to filter the append-only audit trail."""
        member = self.ctx.member(book_id)
        require(
            member.can(Role.ADMIN) or member.can(Role.REVIEWER),
            "仅管理员或审核员可查询日志",
            "forbidden",
            403,
        )
        clauses, args = ["l.book_id=?"], [book_id]
        for key in ("action", "outcome"):
            if filters.get(key):
                clauses.append(f"l.{key}=?")
                args.append(filters[key])
        if filters.get("on"):
            clauses.append("substr(l.created_at,1,10)=?")
            args.append(day(filters["on"]))
        limit = integer(filters.get("limit", 100), "日志条数", 1, 200)
        result = rows(
            self.ctx.db,
            """
            SELECT l.*,u.display_name FROM logs l JOIN users u ON u.id=l.user_id WHERE
            """
            + " AND ".join(clauses)
            + " ORDER BY l.id DESC LIMIT ?",
            (*args, limit),
        )
        for item in result:
            item["details"] = json.loads(item["details"])
        return {"items": result}

    def settlements(self, book_id: str) -> list[dict]:
        """Load original and amended settlement snapshots together."""
        self.ctx.member(book_id)
        result = rows(
            self.ctx.db,
            "SELECT * FROM settlements WHERE book_id=? ORDER BY created_at DESC",
            (book_id,),
        )
        for item in result:
            versions = rows(
                self.ctx.db,
                "SELECT * FROM settlement_versions WHERE settlement_id=? ORDER BY version",
                (item["id"],),
            )
            for version in versions:
                version["snapshot"] = json.loads(version["snapshot"])
            item["versions"] = versions
        return result

    def create_settlement(self, data: dict) -> dict:
        """Freeze the current approved entries using the documented equal-share rule."""
        book_id = data["book_id"]
        self.ctx.member(book_id, Role.ADMIN)
        name = text(data.get("name"), "结算名称", 80)
        pending = self.ctx.db.execute(
            "SELECT 1 FROM entries WHERE book_id=? AND state='pending' LIMIT 1",
            (book_id,),
        ).fetchone()
        requests = self.ctx.db.execute(
            """
            SELECT 1 FROM applications a JOIN entries e ON e.id=a.entry_id
            WHERE e.book_id=? AND a.status='pending' LIMIT 1
            """,
            (book_id,),
        ).fetchone()
        require(not pending and not requests, "请先处理待审核记录与更正申请，再创建结算")
        snapshot = calculation(self.ctx, book_id)
        require(bool(snapshot["entries"]), "当前没有可结算的已审核记录")
        settlement_id = identifier()
        self.ctx.db.execute(
            "INSERT INTO settlements(id,book_id,name,created_at) VALUES(?,?,?,?)",
            (settlement_id, book_id, name, now()),
        )
        self.ctx.db.execute(
            "INSERT INTO settlement_versions VALUES(?,?,?,?,?)",
            (settlement_id, 1, encode(snapshot), "首次结算", now()),
        )
        for entry in snapshot["entries"]:
            self.ctx.db.execute(
                "INSERT INTO settlement_entries VALUES(?,?)", (settlement_id, entry["entry_id"])
            )
        return {"settlement_id": settlement_id, "version": 1, "snapshot": snapshot}
