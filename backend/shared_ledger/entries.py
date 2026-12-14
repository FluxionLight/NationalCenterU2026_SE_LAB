"""Entry lifecycle, independent review, corrections and single-use authorization."""

import json

from shared_ledger.domain import (
    EDITABLE,
    KINDS,
    RevisionInput,
    Role,
    day,
    encode,
    identifier,
    integer,
    money,
    now,
    require,
    text,
)
from shared_ledger.reporting import calculation, refresh_settlements


def revision_input(context, book_id: str, data: dict, *, complete=False, historical=False) -> dict:
    """Validate all ingestion paths against the same monetary and ledger rules."""
    require(isinstance(data, dict), "记录内容必须是对象")
    kind = data.get("kind")
    require(isinstance(kind, str) and kind in KINDS, "请选择收入或支出")
    raw_money = data.get("amount")
    cents = money(raw_money) if raw_money not in (None, "") else None
    category_id = data.get("category_id") or None
    owner_id = data.get("owner_id") or None
    occurred_on = day(data["occurred_on"]) if data.get("occurred_on") else None
    note = text(data.get("note", ""), "备注", 500, optional=True)
    participants = data.get("participants", [])
    require(
        isinstance(participants, list) and all(isinstance(item, str) for item in participants),
        "参与成员必须是列表",
    )
    require(len(participants) == len(set(participants)), "参与成员不能重复")
    if category_id:
        category = context.db.execute(
            "SELECT * FROM categories WHERE id=? AND book_id=?", (category_id, book_id)
        ).fetchone()
        require(category is not None and category["kind"] == kind, "类别方向或所属账本不正确")
        require(historical or category["active"], "该类别已停用")
    if owner_id:
        context.target_member(book_id, owner_id, historical=historical)
    for member_id in participants:
        context.target_member(book_id, member_id, historical=historical)
    if kind == "income":
        require(not participants, "收入记录不能附带支出参与成员")
    if complete:
        require(
            cents is not None
            and category_id is not None
            and owner_id is not None
            and occurred_on is not None,
            "请补齐金额、类别、归属成员与发生日期",
        )
        require(kind == "income" or bool(participants), "支出至少选择一名参与成员")
    return RevisionInput(
        kind, cents, category_id, owner_id, occurred_on, note, tuple(participants)
    ).as_dict()


def external_revision(data: dict) -> dict:
    """Translate an internal revision back into the shared input validator."""
    cents = data.get("cents")
    return {**data, "amount": None if cents is None else f"{cents // 100}.{cents % 100:02d}"}


class EntryService:
    """Apply lifecycle transitions inside the application's write transaction."""

    def __init__(self, context):
        self.ctx = context

    def create(self, data: dict) -> dict:
        """Persist an optional incomplete draft, without affecting the balance."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        revision = revision_input(self.ctx, book_id, data)
        entry_id = self.ctx.create_entry(book_id, member.id, revision)
        return {"entry_id": entry_id, "state": "draft", "revision": 1, "lock_version": 1}

    def _editable(self, data: dict):
        member = self.ctx.member(data["book_id"])
        entry = self.ctx.entry(data["book_id"], data.get("entry_id"))
        self.ctx.expect(entry, integer(data.get("version"), "记录版本"))
        require(entry["creator_id"] == member.id, "只能编辑或撤回本人录入的记录", "forbidden", 403)
        return member, entry

    def edit(self, data: dict) -> dict:
        """Append contents only in draft, rejected or withdrawn state."""
        member, entry = self._editable(data)
        require(
            entry["state"] in EDITABLE, "请先撤回待审核记录，已审核记录需申请更正", "conflict", 409
        )
        revision = revision_input(self.ctx, entry["book_id"], data)
        require(revision["kind"] == entry["kind"], "记录的收入或支出方向不可更改")
        number = entry["revision"] + 1
        before = self.ctx.revision(entry)
        self.ctx.write_revision(entry["id"], number, revision, member.id, "编辑记录")
        self.ctx.db.execute(
            "UPDATE entries SET revision=?,lock_version=lock_version+1 WHERE id=?",
            (number, entry["id"]),
        )
        return {
            "entry_id": entry["id"],
            "revision": number,
            "lock_version": entry["lock_version"] + 1,
            "before": before,
            "after": revision,
        }

    def submit(self, data: dict) -> dict:
        """Check complete contents at submission without silently fixing inputs."""
        _, entry = self._editable(data)
        require(entry["state"] in EDITABLE, "当前状态无法提交", "conflict", 409)
        revision_input(
            self.ctx, entry["book_id"], external_revision(self.ctx.revision(entry)), complete=True
        )
        return self._transition(entry, "pending")

    def withdraw(self, data: dict) -> dict:
        """Compete atomically with review, so only the first valid action wins."""
        _, entry = self._editable(data)
        require(entry["state"] == "pending", "只有待审核记录可以撤回", "conflict", 409)
        return self._transition(entry, "withdrawn")

    def _transition(self, entry, state: str) -> dict:
        self.ctx.db.execute(
            "UPDATE entries SET state=?,lock_version=lock_version+1 WHERE id=?",
            (state, entry["id"]),
        )
        return {
            "entry_id": entry["id"],
            "before_state": entry["state"],
            "state": state,
            "lock_version": entry["lock_version"] + 1,
        }

    def review(self, data: dict) -> dict:
        """Approve other people's records while rechecking available funds."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id, Role.REVIEWER)
        entry = self.ctx.entry(book_id, data.get("entry_id"))
        self.ctx.expect(entry, integer(data.get("version"), "记录版本"))
        require(entry["state"] == "pending", "记录已处理或未提交", "conflict", 409)
        require(entry["creator_id"] != member.id, "不能审核本人录入的普通收支", "forbidden", 403)
        decision = data.get("decision")
        require(decision in ("approve", "reject"), "审核决定无效")
        reason = text(data.get("reason", ""), "审核理由", 500, optional=decision == "approve")
        revision = self.ctx.revision(entry)
        if decision == "approve":
            revision_input(
                self.ctx, book_id, external_revision(revision), complete=True, historical=True
            )
            balance = calculation(self.ctx, book_id)["balance_cents"]
            require(
                entry["kind"] == "income" or balance >= revision["cents"],
                "当前可用余额不足，不能通过这笔普通支出",
                "insufficient_funds",
                409,
            )
        self.ctx.db.execute(
            "INSERT INTO reviews VALUES(?,?,?,?,?,?,?)",
            (identifier(), entry["id"], entry["revision"], member.id, decision, reason, now()),
        )
        return self._transition(entry, "approved" if decision == "approve" else "rejected")

    def request_correction(self, data: dict) -> dict:
        """An unsettled approved entry is replaced or voided after independent review."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        entry = self.ctx.entry(book_id, data.get("entry_id"))
        self.ctx.expect(entry, integer(data.get("version"), "记录版本"))
        require(entry["creator_id"] == member.id, "只能申请更正本人录入的记录", "forbidden", 403)
        require(
            entry["state"] == "approved" and not self.ctx.is_settled(entry["id"]),
            "已结算记录须使用管理员单次授权",
            "conflict",
            409,
        )
        operation = data.get("operation")
        require(operation in ("correct", "void"), "请选择更正或作废")
        reason = text(data.get("reason"), "更正或作废原因", 500)
        replacement = None
        if operation == "correct":
            replacement = revision_input(self.ctx, book_id, data, complete=True, historical=True)
            require(replacement["kind"] == entry["kind"], "不能通过更正改变收支方向")
        pending = self.ctx.db.execute(
            "SELECT 1 FROM applications WHERE entry_id=? AND status='pending'",
            (entry["id"],),
        ).fetchone()
        require(pending is None, "该记录已经有待处理申请", "conflict", 409)
        application_id = identifier()
        self.ctx.db.execute(
            """
            INSERT INTO applications(id,entry_id,applicant_id,expected_version,operation,
                                     replacement,reason,created_at) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                application_id,
                entry["id"],
                member.id,
                entry["lock_version"],
                operation,
                encode(replacement) if replacement else None,
                reason,
                now(),
            ),
        )
        return {"application_id": application_id, "entry_id": entry["id"], "status": "pending"}

    def review_correction(self, data: dict) -> dict:
        """Switch old/new effective entries together, allowing a corrected negative balance."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id, Role.REVIEWER)
        application = self.ctx.db.execute(
            """
            SELECT a.* FROM applications a JOIN entries e ON e.id=a.entry_id
            WHERE a.id=? AND e.book_id=?
            """,
            (data.get("application_id"), book_id),
        ).fetchone()
        require(application is not None, "申请不存在", "not_found", 404)
        require(application["status"] == "pending", "申请已处理", "conflict", 409)
        require(
            application["applicant_id"] != member.id, "不能审核本人提出的更正申请", "forbidden", 403
        )
        decision = data.get("decision")
        require(decision in ("approve", "reject"), "审核决定无效")
        reason = text(data.get("reason", ""), "审核理由", 500, optional=decision == "approve")
        entry = self.ctx.entry(book_id, application["entry_id"])
        self.ctx.expect(entry, application["expected_version"])
        require(
            not self.ctx.is_settled(entry["id"]) and entry["state"] == "approved",
            "原记录状态已经改变",
            "conflict",
            409,
        )
        replacement_id = None
        before = self.ctx.revision(entry)
        if decision == "approve":
            if application["operation"] == "correct":
                replacement = json.loads(application["replacement"])
                replacement_id = self.ctx.create_entry(
                    book_id,
                    application["applicant_id"],
                    replacement,
                    state="approved",
                    reason=application["reason"],
                )
            self._transition(entry, "voided")
        status = "approved" if decision == "approve" else "rejected"
        self.ctx.db.execute(
            """
            UPDATE applications SET status=?,reviewer_id=?,replacement_id=?,review_reason=?
            WHERE id=?
            """,
            (status, member.id, replacement_id, reason, application["id"]),
        )
        return {
            "application_id": application["id"],
            "status": status,
            "before": before,
            "replacement_id": replacement_id,
            "operation": application["operation"],
        }

    def grant(self, data: dict) -> dict:
        """Bind a single correction grant to the administrator, recipient and revision."""
        book_id = data["book_id"]
        administrator = self.ctx.member(book_id, Role.ADMIN)
        entry = self.ctx.entry(book_id, data.get("entry_id"))
        self.ctx.expect(entry, integer(data.get("version"), "记录版本"))
        target = self.ctx.target_member(book_id, data.get("grantee_id"))
        require(target["id"] != administrator.id, "本版暂不允许管理员给自己发放更正授权")
        require(
            entry["state"] == "approved" and self.ctx.is_settled(entry["id"]),
            "单次授权只用于已结算的已审核记录",
        )
        grant_id = identifier()
        self.ctx.db.execute(
            """
            INSERT INTO grants(id,entry_id,revision,administrator_id,grantee_id,created_at)
            VALUES(?,?,?,?,?,?)
            """,
            (grant_id, entry["id"], entry["revision"], administrator.id, target["id"], now()),
        )
        return {
            "grant_id": grant_id,
            "entry_id": entry["id"],
            "revision": entry["revision"],
            "grantee_id": target["id"],
        }

    def correct_settled(self, data: dict) -> dict:
        """Consume the grant with the revision, aggregates and affected settlement versions."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        entry = self.ctx.entry(book_id, data.get("entry_id"))
        self.ctx.expect(entry, integer(data.get("version"), "记录版本"))
        require(
            entry["state"] == "approved" and self.ctx.is_settled(entry["id"]),
            "该记录不属于已结算直接更正范围",
        )
        grant = self.ctx.db.execute(
            "SELECT * FROM grants WHERE id=?", (data.get("grant_id"),)
        ).fetchone()
        require(
            grant is not None
            and grant["entry_id"] == entry["id"]
            and grant["grantee_id"] == member.id
            and grant["revision"] == entry["revision"]
            and grant["used_at"] is None,
            "授权无效、已使用或与成员及记录版本不匹配",
            "conflict",
            409,
        )
        reason = text(data.get("reason"), "更正原因", 500)
        cents = money(data.get("amount"))
        before = self.ctx.revision(entry)
        after = {**before, "cents": cents}
        number = entry["revision"] + 1
        self.ctx.write_revision(entry["id"], number, after, member.id, reason)
        self.ctx.db.execute(
            "UPDATE entries SET revision=?,lock_version=lock_version+1 WHERE id=?",
            (number, entry["id"]),
        )
        self.ctx.db.execute(
            "UPDATE grants SET used_at=?,used_revision=? WHERE id=?", (now(), number, grant["id"])
        )
        refresh_settlements(self.ctx, entry["id"], reason)
        return {
            "entry_id": entry["id"],
            "revision": number,
            "grant_id": grant["id"],
            "administrator_id": grant["administrator_id"],
            "before": before,
            "after": after,
            "balance_cents": calculation(self.ctx, book_id)["balance_cents"],
        }
