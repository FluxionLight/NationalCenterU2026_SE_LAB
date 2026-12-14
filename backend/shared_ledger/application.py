"""Public application boundary, authenticated dispatch and idempotent writes."""

import json
import re
import sqlite3

from shared_ledger.auth import AuthService
from shared_ledger.domain import BusinessError, digest, encode, now, require, utf8
from shared_ledger.entries import EntryService
from shared_ledger.extras import ExtraService
from shared_ledger.members import MemberService
from shared_ledger.reporting import QueryService, calculation
from shared_ledger.storage import Context, Database, rows

COMMANDS = {
    "book.create": (MemberService, "create_book"),
    "invite.create": (MemberService, "create_invite"),
    "invite.accept": (MemberService, "accept_invite"),
    "member.roles": (MemberService, "set_roles"),
    "member.leave": (MemberService, "leave"),
    "category.save": (MemberService, "save_category"),
    "entry.create": (EntryService, "create"),
    "entry.edit": (EntryService, "edit"),
    "entry.submit": (EntryService, "submit"),
    "entry.withdraw": (EntryService, "withdraw"),
    "entry.review": (EntryService, "review"),
    "correction.request": (EntryService, "request_correction"),
    "correction.review": (EntryService, "review_correction"),
    "grant.create": (EntryService, "grant"),
    "grant.use": (EntryService, "correct_settled"),
    "budget.create": (ExtraService, "create_budget"),
    "plan.create": (ExtraService, "create_plan"),
    "import.commit": (ExtraService, "import_commit"),
    "settlement.create": (QueryService, "create_settlement"),
}


class Application:
    """One API for the browser, CLI demonstrations and automated checks."""

    def __init__(self, database_path):
        self.database = Database(database_path)
        self.auth = AuthService(self.database)

    def command(self, token: str, action: str, payload: dict, request_id: str) -> dict:
        """Replay a committed result only for the same actor and identical input."""
        require(isinstance(action, str) and action in COMMANDS, "未知业务操作", "not_found", 404)
        payload = self._payload(payload, "请求数据")
        require(
            isinstance(request_id, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{8,128}", request_id)),
            "请求需要 8 至 128 位唯一操作标识",
        )
        fingerprint = digest(encode({"action": action, "payload": payload}))
        user_id = None
        try:
            with self.database.transaction() as connection:
                user_id = self.auth.user(connection, token)
                context = Context(connection, user_id)
                saved = connection.execute(
                    "SELECT * FROM requests WHERE user_id=? AND request_id=?", (user_id, request_id)
                ).fetchone()
                if saved is not None:
                    require(
                        saved["fingerprint"] == fingerprint,
                        "同一个请求标识不能用于不同内容",
                        "conflict",
                        409,
                    )
                    result = json.loads(saved["result"])
                    scope = result.get("book_id") or payload.get("book_id")
                    if scope and action != "member.leave":
                        context.member(scope)
                    return result
                if action not in ("book.create", "invite.accept"):
                    require(isinstance(payload.get("book_id"), str), "请指定账本")
                    context.member(payload["book_id"])
                service, method = COMMANDS[action]
                result = getattr(service(context), method)(payload)
                book_id = result.get("book_id") or payload.get("book_id")
                details = {"request_id": request_id, "result": self._redact(result)}
                context.log(book_id, action, "success", details)
                connection.execute(
                    "INSERT INTO requests VALUES(?,?,?,?,?)",
                    (user_id, request_id, fingerprint, encode(result), now()),
                )
                return result
        except BusinessError as error:
            if user_id:
                self._rejected(user_id, payload.get("book_id"), action, request_id, error)
            raise
        except sqlite3.IntegrityError as error:
            failure = BusinessError("数据关联或唯一性冲突，请刷新后重试", "conflict", 409)
            if user_id:
                self._rejected(user_id, payload.get("book_id"), action, request_id, failure)
            raise failure from error

    def _rejected(self, user_id, book_id, action, request_id, error):
        """Record a rejected attempt after rolling back all business mutations."""
        with self.database.transaction() as connection:
            if (
                book_id
                and connection.execute("SELECT 1 FROM books WHERE id=?", (book_id,)).fetchone()
                is None
            ):
                book_id = None
            Context(connection, user_id).log(
                book_id,
                action,
                "rejected",
                {"request_id": request_id, "error": str(error), "code": error.code},
            )

    @staticmethod
    def _payload(value, label):
        """Validate shared scalar fields before dispatch and database binding."""
        require(isinstance(value, dict), f"{label}必须是对象")
        for key, item in value.items():
            require(isinstance(key, str), "字段名称必须是文本")
            utf8(key, "字段名称")
            if key.endswith("_id") or key in {"kind", "state", "action", "outcome"}:
                require(item is None or isinstance(item, str), f"{key} 必须是文本")
            if isinstance(item, str):
                utf8(item, key)
        return value

    @staticmethod
    def _redact(value):
        """Avoid putting bearer secrets or an entire imported file in the audit trail."""
        if isinstance(value, dict):
            return {
                key: Application._redact(item)
                for key, item in value.items()
                if key not in ("token", "password", "csv")
            }
        if isinstance(value, list):
            return [Application._redact(item) for item in value]
        return value

    def query(self, token: str, name: str, payload: dict | None = None):  # pylint: disable=too-many-return-statements
        """Return a coherent read without allowing arbitrary method dispatch."""
        data = self._payload({} if payload is None else payload, "查询数据")
        require(isinstance(name, str), "查询名称必须是文本")
        with self.database.snapshot() as connection:
            user_id = self.auth.user(connection, token)
            context = Context(connection, user_id)
            query = QueryService(context)
            if name == "me":
                return dict(
                    connection.execute(
                        "SELECT id,username,display_name FROM users WHERE id=?",
                        (user_id,),
                    ).fetchone()
                )
            if name == "books":
                return query.books()
            book_id = data.get("book_id")
            context.member(book_id)
            direct = {
                "members": query.members,
                "categories": query.categories,
                "settlements": query.settlements,
                "budgets": ExtraService(context).budgets,
                "plans": ExtraService(context).plans,
                "exit_preview": MemberService(context).exit_preview,
            }
            filtered = {
                "entries": query.entries,
                "statistics": query.statistics,
                "logs": query.logs,
            }
            if name in direct:
                return direct[name](book_id)
            if name in filtered:
                return filtered[name](book_id, data)
            if name == "balance":
                return calculation(context, book_id)
            if name == "detail":
                return query.detail(book_id, data.get("entry_id"))
            if name == "import_preview":
                return ExtraService(context).import_preview(data)
            if name == "workbench":
                return self._workbench(context, query, book_id)
            raise BusinessError("查询不存在", "not_found", 404)

    @staticmethod
    def _workbench(context, query, book_id) -> dict:
        member = context.member(book_id)
        return {
            "book_id": book_id,
            "member_id": member.id,
            "roles": sorted(member.roles),
            "members": query.members(book_id),
            "categories": query.categories(book_id),
            "balance": calculation(context, book_id),
            "entries": query.entries(book_id, {}),
            "budgets": ExtraService(context).budgets(book_id),
            "plans": ExtraService(context).plans(book_id),
            "settlements": query.settlements(book_id),
            "applications": rows(
                context.db,
                """
                SELECT a.* FROM applications a JOIN entries e ON e.id=a.entry_id
                WHERE e.book_id=? ORDER BY a.created_at DESC LIMIT 100
                """,
                (book_id,),
            ),
            "grants": rows(
                context.db,
                """
                SELECT g.* FROM grants g JOIN entries e ON e.id=g.entry_id
                WHERE e.book_id=? ORDER BY g.created_at DESC LIMIT 100
                """,
                (book_id,),
            ),
        }
