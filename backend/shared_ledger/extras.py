"""Immutable budgets, local savings targets and authorized CSV-assisted bookkeeping."""

import csv
from io import StringIO

from shared_ledger.domain import (
    BusinessError,
    Role,
    day,
    identifier,
    money,
    month,
    now,
    require,
    text,
)
from shared_ledger.entries import revision_input
from shared_ledger.storage import active_entries, rows


class ExtraService:
    """Keep optional planning and import paths subject to ordinary ledger invariants."""

    def __init__(self, context):
        self.ctx = context

    def create_budget(self, data: dict) -> dict:
        """Create exactly one immutable amount for a ledger month."""
        member = self.ctx.member(data["book_id"], Role.ADMIN)
        period = month(data.get("month"))
        cents = money(data.get("amount"))
        exists = self.ctx.db.execute(
            "SELECT 1 FROM budgets WHERE book_id=? AND month=?", (member.book_id, period)
        ).fetchone()
        require(exists is None, "该月预算已存在，创建后不可修改或重建", "conflict", 409)
        self.ctx.db.execute(
            "INSERT INTO budgets VALUES(?,?,?,?,?)",
            (member.book_id, period, cents, member.id, now()),
        )
        return {"book_id": member.book_id, "month": period, "cents": cents}

    def budgets(self, book_id: str) -> list[dict]:
        """Recompute usage from latest effective expenses and show an 80% warning."""
        self.ctx.member(book_id)
        expenses = [
            entry for entry in active_entries(self.ctx, book_id) if entry["kind"] == "expense"
        ]
        result = rows(
            self.ctx.db, "SELECT * FROM budgets WHERE book_id=? ORDER BY month DESC", (book_id,)
        )
        for budget in result:
            used = sum(
                entry["cents"]
                for entry in expenses
                if entry["occurred_on"].startswith(budget["month"])
            )
            budget["used_cents"] = used
            budget["remaining_cents"] = budget["cents"] - used
            budget["warning"] = (
                "exceeded"
                if used >= budget["cents"]
                else ("near" if used * 100 >= budget["cents"] * 80 else "normal")
            )
        return result

    def create_plan(self, data: dict) -> dict:
        """Create a local plan whose progress uses approved attributed income."""
        member = self.ctx.member(data["book_id"], Role.ADMIN)
        name = text(data.get("name"), "计划名称", 80)
        cents = money(data.get("amount"))
        require(cents > 0, "存钱目标必须大于 0")
        start, due = day(data.get("start_on")), day(data.get("due_on"))
        require(start <= due, "截止日期不能早于开始日期")
        plan_id = identifier()
        self.ctx.db.execute(
            "INSERT INTO plans VALUES(?,?,?,?,?,?,?,?)",
            (plan_id, member.book_id, name, cents, start, due, member.id, now()),
        )
        return {"plan_id": plan_id, "name": name, "target_cents": cents}

    def plans(self, book_id: str) -> list[dict]:
        """Show income progress and a clearly stated local accounting interpretation."""
        self.ctx.member(book_id)
        entries = active_entries(self.ctx, book_id)
        result = rows(
            self.ctx.db, "SELECT * FROM plans WHERE book_id=? ORDER BY created_at DESC", (book_id,)
        )
        for plan in result:
            income = sum(
                entry["cents"]
                for entry in entries
                if entry["kind"] == "income"
                and plan["start_on"] <= entry["occurred_on"] <= plan["due_on"]
            )
            plan["progress_cents"] = income
            plan["percent"] = round(income * 100 / plan["cents"], 1)
            plan["completed"] = income >= plan["cents"]
            plan["overdue"] = now()[:10] > plan["due_on"] and not plan["completed"]
            plan["rule"] = "期间已审核收入，支出不扣减，收入更正后重算"
        return result

    def import_preview(self, data: dict) -> dict:
        """Parse an explicitly provided CSV with a stable external transaction ID."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        source = text(data.get("source"), "数据来源", 80)
        content = text(data.get("csv"), "CSV 内容", 500_000)
        reader = csv.DictReader(StringIO(content.lstrip("\ufeff")), strict=True)
        required = {"source_id", "kind", "amount", "category", "date", "note"}
        try:
            fields = reader.fieldnames
        except csv.Error as error:
            raise BusinessError("CSV 表头格式无法识别或字段过长") from error
        require(
            fields is not None and required <= set(fields),
            "CSV 表头需要 source_id,kind,amount,category,date,note",
        )
        require(len(fields) == len(set(fields)), "CSV 表头不能重复")
        members = [
            row[0]
            for row in self.ctx.db.execute(
                "SELECT id FROM members WHERE book_id=? AND active=1 ORDER BY id",
                (book_id,),
            )
        ]
        categories = {
            (row["kind"], row["name"]): row["id"]
            for row in self.ctx.db.execute(
                "SELECT * FROM categories WHERE book_id=? AND active=1",
                (book_id,),
            )
        }
        result, seen = [], set()
        try:
            for number, record in enumerate(reader, 2):
                require(number <= 501, "每次最多导入 500 条记录")
                item = {"line": number, "source_id": record.get("source_id"), "status": "valid"}
                try:
                    require(None not in record, "CSV 数据列数超过表头")
                    source_id = text(record.get("source_id"), "来源记录编号", 100)
                    require(source_id not in seen, "文件内来源编号重复")
                    seen.add(source_id)
                    duplicate = self.ctx.db.execute(
                        "SELECT 1 FROM imports WHERE book_id=? AND source=? AND source_id=?",
                        (book_id, source, source_id),
                    ).fetchone()
                    require(duplicate is None, "该来源记录已导入")
                    kind = record.get("kind")
                    require(
                        (kind, record.get("category")) in categories, "类别不存在或收支方向不匹配"
                    )
                    candidate = {
                        "kind": kind,
                        "amount": record.get("amount"),
                        "occurred_on": record.get("date"),
                        "note": record.get("note"),
                        "owner_id": member.id,
                        "category_id": categories[(kind, record.get("category"))],
                        "participants": members if kind == "expense" else [],
                    }
                    item["revision"] = revision_input(self.ctx, book_id, candidate, complete=True)
                except BusinessError as error:
                    item.update(status="invalid", error=str(error))
                result.append(item)
        except csv.Error as error:
            raise BusinessError("CSV 格式无法识别") from error
        require(bool(result), "CSV 没有数据行")
        return {
            "source": source,
            "items": result,
            "valid": sum(item["status"] == "valid" for item in result),
        }

    def import_commit(self, data: dict) -> dict:
        """Recheck the original CSV on commit; insert candidates as ordinary drafts."""
        book_id = data["book_id"]
        member = self.ctx.member(book_id)
        require(data.get("consent") is True, "请确认你有权导入这份账单")
        preview = self.import_preview(data)
        imported = []
        for item in preview["items"]:
            if item["status"] == "valid":
                entry_id = self.ctx.create_entry(
                    book_id, member.id, item["revision"], reason="CSV 自动映射"
                )
                self.ctx.db.execute(
                    "INSERT INTO imports VALUES(?,?,?,?,?)",
                    (book_id, preview["source"], item["source_id"], entry_id, now()),
                )
                imported.append(entry_id)
        return {
            "book_id": book_id,
            "entry_ids": imported,
            "imported": len(imported),
            "skipped": len(preview["items"]) - len(imported),
            "items": preview["items"],
        }
