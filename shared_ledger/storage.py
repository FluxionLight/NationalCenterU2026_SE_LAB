"""SQLite unit of work, membership access and immutable revision storage."""

import json
import sqlite3
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from shared_ledger.domain import Member, Role, encode, identifier, now, require


class Database:
    """Open one connection per operation, serializing writes across processes."""

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            require(version in (0, 1), "数据库版本高于当前程序支持的版本")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                files("shared_ledger").joinpath("schema.sql").read_text("utf-8")
            )

    @contextmanager
    def connect(self):
        """Close connections even after failures and enable referential checks."""
        connection = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        """Use an immediate transaction to avoid stale check-then-write races."""
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    @contextmanager
    def snapshot(self):
        """Keep a compound read coherent with the current committed revision."""
        with self.connect() as connection:
            connection.execute("BEGIN")
            try:
                yield connection
            finally:
                connection.rollback()

    def integrity(self) -> dict:
        """Expose a maintenance check without altering application data."""
        with self.connect() as connection:
            check = connection.execute("PRAGMA integrity_check").fetchone()[0]
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        return {"integrity": check, "foreign_key_errors": len(foreign_keys)}


class Context:
    """Request-scoped state and shared access guards for all business modules."""

    def __init__(self, connection, user_id: str):
        self.db = connection
        self.user_id = user_id

    def member(self, book_id: str, role: Role | None = None) -> Member:
        """Always check current membership, including before cached replies."""
        require(isinstance(book_id, str), "请指定有效账本")
        row = self.db.execute(
            "SELECT * FROM members WHERE book_id=? AND user_id=? AND active=1",
            (book_id, self.user_id),
        ).fetchone()
        require(row is not None, "你当前没有该账本的访问权限", "forbidden", 403)
        member = Member.from_row(row)
        require(role is None or member.can(role), "当前角色无权执行此操作", "forbidden", 403)
        return member

    def target_member(self, book_id: str, member_id: str, *, historical=False):
        """Reject references crossing ledger boundaries or inactive new owners."""
        row = self.db.execute(
            "SELECT * FROM members WHERE id=? AND book_id=?", (member_id, book_id)
        ).fetchone()
        require(row is not None and (historical or row["active"]), "成员无效或不属于当前账本")
        return row

    def entry(self, book_id: str, entry_id: str):
        """Load the current entry only through its authorized ledger."""
        self.member(book_id)
        require(isinstance(entry_id, str), "请指定有效记录")
        row = self.db.execute(
            "SELECT * FROM entries WHERE id=? AND book_id=?",
            (entry_id, book_id),
        ).fetchone()
        require(row is not None, "记录不存在", "not_found", 404)
        return row

    def expect(self, entry, version: int):
        """A change of state or contents invalidates an old editor page."""
        require(entry["lock_version"] == version, "记录已发生变化，请刷新后重试", "conflict", 409)

    def revision(self, entry, number: int | None = None) -> dict:
        """Resolve a revision and preserve original member and category IDs."""
        row = self.db.execute(
            "SELECT * FROM revisions WHERE entry_id=? AND number=?",
            (entry["id"], number or entry["revision"]),
        ).fetchone()
        result = dict(row)
        result["kind"] = entry["kind"]
        result["participants"] = json.loads(result["participants"])
        return result

    def write_revision(self, entry_id: str, number: int, data: dict, author_id: str, reason: str):
        """Append history, never replace previously saved revision contents."""
        self.db.execute(
            "INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                entry_id,
                number,
                data["cents"],
                data["category_id"],
                data["owner_id"],
                data["occurred_on"],
                data["note"],
                encode(data["participants"]),
                author_id,
                reason,
                now(),
            ),
        )

    def create_entry(
        self, book_id: str, creator_id: str, data: dict, *, state="draft", reason="新建记录"
    ) -> str:
        """Create an entry and its first revision in the surrounding transaction."""
        entry_id = identifier()
        self.db.execute(
            "INSERT INTO entries(id,book_id,creator_id,kind,state,created_at) VALUES(?,?,?,?,?,?)",
            (entry_id, book_id, creator_id, data["kind"], state, now()),
        )
        self.write_revision(entry_id, 1, data, creator_id, reason)
        return entry_id

    def is_settled(self, entry_id: str) -> bool:
        """Settlement is a relation, independent of the review state."""
        return (
            self.db.execute(
                "SELECT 1 FROM settlement_entries WHERE entry_id=? LIMIT 1",
                (entry_id,),
            ).fetchone()
            is not None
        )

    def log(self, book_id: str | None, action: str, outcome: str, details: dict):
        """Store audit evidence within the successful operation's transaction."""
        self.db.execute(
            "INSERT INTO logs(book_id,user_id,action,outcome,details,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (book_id, self.user_id, action, outcome, encode(details), now()),
        )


def rows(connection, sql: str, arguments=()) -> list[dict]:
    """Materialize database rows as serializable mappings."""
    return [dict(row) for row in connection.execute(sql, arguments).fetchall()]


def active_entries(context: Context, book_id: str, entry_ids=None) -> list[dict]:
    """Read only the latest approved revision of each effective entry."""
    result = rows(
        context.db,
        """
        SELECT e.id,e.creator_id,e.kind,e.state,e.revision,e.lock_version,
               r.cents,r.category_id,r.owner_id,r.occurred_on,r.note,r.participants
        FROM entries e JOIN revisions r ON r.entry_id=e.id AND r.number=e.revision
        WHERE e.book_id=? AND e.state='approved' ORDER BY e.created_at,e.id
        """,
        (book_id,),
    )
    if entry_ids is not None:
        selected = set(entry_ids)
        result = [entry for entry in result if entry["id"] in selected]
    for entry in result:
        entry["participants"] = json.loads(entry["participants"])
    return result
