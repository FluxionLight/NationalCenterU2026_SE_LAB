"""Ledger creation, invitation consumption and atomic administrator succession."""

import json
import secrets
from urllib.parse import parse_qs, urlparse

from shared_ledger.domain import Role, digest, encode, identifier, now, require, text
from shared_ledger.reporting import calculation
from shared_ledger.storage import rows


class MemberService:
    """Membership operations share the caller's transaction and current identity."""

    def __init__(self, context):
        self.ctx = context

    def create_book(self, data: dict) -> dict:
        """Create the book, initial administrator, and useful starter categories."""
        name = text(data.get("name"), "账本名称", 80)
        book_id, member_id = identifier(), identifier()
        self.ctx.db.execute("INSERT INTO books VALUES(?,?,?)", (book_id, name, now()))
        self.ctx.db.execute(
            "INSERT INTO members(id,book_id,user_id,roles,joined_at) VALUES(?,?,?,?,?)",
            (member_id, book_id, self.ctx.user_id, encode(["member", "admin"]), now()),
        )
        for kind, category in [
            ("income", "共同存入"),
            ("expense", "餐饮"),
            ("expense", "住宿"),
            ("expense", "交通"),
        ]:
            self.ctx.db.execute(
                "INSERT INTO categories(id,book_id,name,kind) VALUES(?,?,?,?)",
                (identifier(), book_id, category, kind),
            )
        return {"book_id": book_id, "member_id": member_id, "name": name}

    def create_invite(self, data: dict) -> dict:
        """Generate an unexpired single-use invitation for this ledger."""
        member = self.ctx.member(data["book_id"], Role.ADMIN)
        token = secrets.token_urlsafe(24)
        invite_id = identifier()
        self.ctx.db.execute(
            "INSERT INTO invites(id,book_id,token_hash,creator_id,created_at) VALUES(?,?,?,?,?)",
            (invite_id, member.book_id, digest(token), member.id, now()),
        )
        return {"invite_id": invite_id, "book_id": member.book_id, "token": token}

    def accept_invite(self, data: dict) -> dict:
        """Consume the invitation only when a new active membership is committed."""
        token = text(data.get("token"), "邀请链接", 500)
        if "?" in token:
            token = parse_qs(urlparse(token).query).get("invite", [""])[0]
        row = self.ctx.db.execute(
            "SELECT * FROM invites WHERE token_hash=?", (digest(token),)
        ).fetchone()
        require(row is not None, "邀请链接无效", "not_found", 404)
        require(row["used_at"] is None, "邀请链接已使用", "conflict", 409)
        existing = self.ctx.db.execute(
            "SELECT 1 FROM members WHERE book_id=? AND user_id=? AND active=1",
            (row["book_id"], self.ctx.user_id),
        ).fetchone()
        require(existing is None, "你已经是该账本的成员", "conflict", 409)
        member_id = identifier()
        self.ctx.db.execute(
            "INSERT INTO members(id,book_id,user_id,roles,joined_at) VALUES(?,?,?,?,?)",
            (member_id, row["book_id"], self.ctx.user_id, encode(["member"]), now()),
        )
        self.ctx.db.execute(
            "UPDATE invites SET used_by=?,used_at=? WHERE id=?", (member_id, now(), row["id"])
        )
        return {"book_id": row["book_id"], "member_id": member_id}

    def set_roles(self, data: dict) -> dict:
        """Combine roles while preventing demotion of the final administrator."""
        book_id = data["book_id"]
        self.ctx.member(book_id, Role.ADMIN)
        target = self.ctx.target_member(book_id, data.get("member_id"))
        requested = data.get("roles")
        require(
            isinstance(requested, list) and all(isinstance(role, str) for role in requested),
            "角色必须是列表",
        )
        roles = set(requested) | {"member"}
        require(roles <= {"member", "admin", "reviewer"}, "角色无效")
        current = json.loads(target["roles"])
        if "admin" in current and "admin" not in roles:
            others = self._administrators(book_id, target["id"])
            require(bool(others), "最后一名管理员需通过退出移交，不能直接取消管理角色")
        self.ctx.db.execute(
            "UPDATE members SET roles=? WHERE id=?", (encode(sorted(roles)), target["id"])
        )
        return {"member_id": target["id"], "before": current, "roles": sorted(roles)}

    def save_category(self, data: dict) -> dict:
        """Create, rename or deactivate categories without losing history."""
        book_id = data["book_id"]
        self.ctx.member(book_id, Role.ADMIN)
        name = text(data.get("name"), "类别名称", 40)
        kind = data.get("kind")
        require(kind in ("income", "expense"), "类别方向无效")
        category_id = data.get("category_id")
        existing = self.ctx.db.execute(
            "SELECT * FROM categories WHERE book_id=? AND name=? AND kind=?",
            (book_id, name, kind),
        ).fetchone()
        require(existing is None or existing["id"] == category_id, "同方向的类别名称已存在")
        if category_id:
            row = self.ctx.db.execute(
                "SELECT * FROM categories WHERE id=? AND book_id=?", (category_id, book_id)
            ).fetchone()
            require(row is not None and row["kind"] == kind, "不能更改类别的收入或支出方向")
            require(isinstance(data.get("active", True), bool), "启用状态无效")
            self.ctx.db.execute(
                "UPDATE categories SET name=?,active=? WHERE id=?",
                (name, int(data.get("active", True)), category_id),
            )
        else:
            category_id = identifier()
            self.ctx.db.execute(
                "INSERT INTO categories(id,book_id,name,kind) VALUES(?,?,?,?)",
                (category_id, book_id, name, kind),
            )
        return {"category_id": category_id, "name": name}

    def _administrators(self, book_id: str, excluded: str) -> list[dict]:
        members = rows(
            self.ctx.db,
            "SELECT * FROM members WHERE book_id=? AND active=1 AND id<>?",
            (book_id, excluded),
        )
        return [member for member in members if "admin" in json.loads(member["roles"])]

    def exit_preview(self, book_id: str) -> dict:
        """Show remaining candidates ranked by approved attributed net savings."""
        member = self.ctx.member(book_id)
        remaining = rows(
            self.ctx.db,
            """
            SELECT m.*,u.display_name FROM members m JOIN users u ON u.id=m.user_id
            WHERE m.book_id=? AND m.active=1 AND m.id<>? ORDER BY m.id
            """,
            (book_id, member.id),
        )
        needs_successor = member.can(Role.ADMIN) and not self._administrators(book_id, member.id)
        totals = calculation(self.ctx, book_id)["members"]
        by_member = {item["member_id"]: item for item in totals}
        candidates = [
            {
                "member_id": item["id"],
                "name": item["display_name"],
                "net_cents": by_member[item["id"]]["net_cents"],
            }
            for item in remaining
        ]
        maximum = max((item["net_cents"] for item in candidates), default=None)
        highest = [item for item in candidates if item["net_cents"] == maximum]
        pending = self.ctx.db.execute(
            "SELECT 1 FROM entries WHERE book_id=? AND creator_id=? AND state='pending' LIMIT 1",
            (book_id, member.id),
        ).fetchone()
        applications = self.ctx.db.execute(
            "SELECT 1 FROM applications WHERE applicant_id=? AND status='pending' LIMIT 1",
            (member.id,),
        ).fetchone()
        reason = ""
        if pending or applications:
            reason = "请先撤回待审核记录或处理待决更正申请，再退出"
        if needs_successor and not highest:
            reason = "当前没有可接任的成员，请先邀请成员"
        return {
            "needs_successor": needs_successor,
            "candidates": highest,
            "can_exit": not reason,
            "reason": reason,
        }

    def leave(self, data: dict) -> dict:
        """End membership and promote the verified successor in one transaction."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        preview = self.exit_preview(book_id)
        require(preview["can_exit"], preview["reason"], "conflict", 409)
        successor = None
        if preview["needs_successor"]:
            candidates = preview["candidates"]
            selected = data.get("successor_id")
            require(
                selected is None or selected in {item["member_id"] for item in candidates},
                "所选成员已不在最高净额候选中，请刷新并重新确认",
                "conflict",
                409,
            )
            successor = (
                candidates[0]["member_id"] if len(candidates) == 1 else data.get("successor_id")
            )
            require(
                successor in {item["member_id"] for item in candidates},
                "请从当前并列最高成员中选定接任者，排名变化时需刷新",
                "conflict",
                409,
            )
            target = self.ctx.target_member(book_id, successor)
            roles = set(json.loads(target["roles"])) | {"admin"}
            self.ctx.db.execute(
                "UPDATE members SET roles=? WHERE id=?", (encode(sorted(roles)), successor)
            )
        self.ctx.db.execute("UPDATE members SET active=0,left_at=? WHERE id=?", (now(), member.id))
        return {
            "book_id": book_id,
            "left": True,
            "successor_id": successor,
            "candidates_at_exit": preview["candidates"],
        }
