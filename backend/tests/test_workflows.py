"""Regression checks for the three UML sequences and shared ledger invariants."""

import json
import shutil
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from shared_ledger.application import Application
from shared_ledger.domain import BusinessError, equal_shares, identifier, money
from shared_ledger.storage import Context


class LedgerCase(unittest.TestCase):
    """Copy a small authenticated fixture, isolating every test's database."""

    @classmethod
    def setUpClass(cls):
        cls.fixture_directory = tempfile.TemporaryDirectory()
        cls.fixture = Path(cls.fixture_directory.name) / "base.db"
        app = Application(cls.fixture)
        cls.tokens = {}
        for username, name in [
            ("zhou", "周晴"),
            ("lin", "林宁"),
            ("xuyan", "许言"),
            ("guest", "访客"),
        ]:
            app.auth.register(username, "TestPassword!", name)
            cls.tokens[username] = app.auth.login(username, "TestPassword!")["token"]
        book = app.command(cls.tokens["zhou"], "book.create", {"name": "旅行账本"}, identifier())
        cls.book = book["book_id"]
        cls.member = {"zhou": book["member_id"]}
        for username in ("lin", "xuyan"):
            invite = app.command(
                cls.tokens["zhou"], "invite.create", {"book_id": cls.book}, identifier()
            )
            joined = app.command(
                cls.tokens[username], "invite.accept", {"token": invite["token"]}, identifier()
            )
            cls.member[username] = joined["member_id"]
        app.command(
            cls.tokens["zhou"],
            "member.roles",
            {"book_id": cls.book, "member_id": cls.member["xuyan"], "roles": ["reviewer"]},
            identifier(),
        )
        cls.categories = {
            item["name"]: item["id"]
            for item in app.query(cls.tokens["lin"], "categories", {"book_id": cls.book})
        }
        with app.database.connect() as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    @classmethod
    def tearDownClass(cls):
        cls.fixture_directory.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        path = Path(self.temporary.name) / "test.db"
        shutil.copyfile(self.fixture, path)
        self.app = Application(path)

    def tearDown(self):
        self.temporary.cleanup()

    def command(self, action, payload=None, user="lin", request_id=None):
        return self.app.command(
            self.tokens[user],
            action,
            {"book_id": self.book, **(payload or {})},
            request_id or identifier(),
        )

    def query(self, name, payload=None, user="lin"):
        return self.app.query(self.tokens[user], name, {"book_id": self.book, **(payload or {})})

    def create(
        self, value="600.00", kind="income", *, approved=False, owner=None, participants=None
    ):
        entry = self.command(
            "entry.create",
            {
                "kind": kind,
                "amount": value,
                "owner_id": owner or self.member["lin"],
                "category_id": self.categories["共同存入" if kind == "income" else "住宿"],
                "occurred_on": "2026-11-29",
                "note": "测试账目",
                "participants": (participants or [self.member["lin"], self.member["xuyan"]])
                if kind == "expense"
                else [],
            },
        )
        if approved:
            self.command("entry.submit", {"entry_id": entry["entry_id"], "version": 1})
            self.command(
                "entry.review",
                {"entry_id": entry["entry_id"], "version": 2, "decision": "approve"},
                user="xuyan",
            )
        return entry["entry_id"]

    def settled(self):
        income = self.create(approved=True)
        self.create("450.00", "expense", approved=True)
        result = self.command("settlement.create", {"name": "本次结算"}, user="zhou")
        grant = self.command(
            "grant.create",
            {"entry_id": income, "version": 3, "grantee_id": self.member["lin"]},
            user="zhou",
        )
        return income, result["settlement_id"], grant["grant_id"]

    def concurrently(self, *callbacks):
        def attempt(callback):
            try:
                return callback()
            except BusinessError as error:
                return error

        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(attempt, callbacks))


class WorkflowTests(LedgerCase):
    """Behavior checks go through the application's normal authenticated boundary."""

    def test_money_range_and_precision(self):
        for value, expected in [("0", 0), ("0.01", 1), ("12.3", 1230), ("20000.00", 2000000)]:
            self.assertEqual(money(value), expected)
        for invalid in ["", "-1", "1.001", "1e2", "20000.01", "NaN", "01", "1.", True, 2]:
            with self.subTest(value=invalid), self.assertRaises(BusinessError):
                money(invalid)

    def test_cent_remainder_is_exact(self):
        self.assertEqual(equal_shares(101, ["c", "a", "b"]), {"a": 34, "b": 34, "c": 33})

    def test_password_and_session(self):
        with self.assertRaises(BusinessError):
            self.app.auth.login("lin", "incorrect")
        with self.assertRaises(BusinessError):
            self.app.auth.register("LIN", "TestPassword!", "重复用户")
        session = self.app.auth.login("lin", "TestPassword!")
        self.app.auth.logout(session["token"])
        with self.assertRaises(BusinessError):
            self.app.query(session["token"], "books")

    def test_incomplete_draft_has_no_effect(self):
        entry = self.command("entry.create", {"kind": "expense"})
        self.assertEqual(self.query("balance")["balance_cents"], 0)
        with self.assertRaises(BusinessError):
            self.command("entry.submit", {"entry_id": entry["entry_id"], "version": 1})

    def test_review_then_withdraw_is_conflict(self):
        entry = self.create()
        self.command("entry.submit", {"entry_id": entry, "version": 1})
        self.command(
            "entry.review", {"entry_id": entry, "version": 2, "decision": "approve"}, user="xuyan"
        )
        with self.assertRaises(BusinessError) as caught:
            self.command("entry.withdraw", {"entry_id": entry, "version": 2})
        self.assertEqual(caught.exception.code, "conflict")

    def test_withdraw_edit_and_resubmit(self):
        entry = self.create()
        self.command("entry.submit", {"entry_id": entry, "version": 1})
        self.command("entry.withdraw", {"entry_id": entry, "version": 2})
        current = self.query("detail", {"entry_id": entry})
        rev = current["revisions"][-1]
        self.command(
            "entry.edit",
            {
                "entry_id": entry,
                "version": 3,
                "kind": "income",
                "amount": "500",
                "category_id": rev["category_id"],
                "owner_id": rev["owner_id"],
                "occurred_on": rev["occurred_on"],
                "participants": [],
                "note": "改正",
            },
        )
        self.command("entry.submit", {"entry_id": entry, "version": 4})
        self.assertEqual(self.query("detail", {"entry_id": entry})["state"], "pending")

    def test_reject_requires_reason(self):
        entry = self.create()
        self.command("entry.submit", {"entry_id": entry, "version": 1})
        with self.assertRaises(BusinessError):
            self.command(
                "entry.review",
                {"entry_id": entry, "version": 2, "decision": "reject"},
                user="xuyan",
            )
        self.command(
            "entry.review",
            {"entry_id": entry, "version": 2, "decision": "reject", "reason": "金额需确认"},
            user="xuyan",
        )
        self.assertEqual(self.query("detail", {"entry_id": entry})["state"], "rejected")

    def test_self_review_is_forbidden(self):
        self.command(
            "member.roles", {"member_id": self.member["lin"], "roles": ["reviewer"]}, user="zhou"
        )
        entry = self.create()
        self.command("entry.submit", {"entry_id": entry, "version": 1})
        with self.assertRaises(BusinessError):
            self.command("entry.review", {"entry_id": entry, "version": 2, "decision": "approve"})

    def test_repeated_request_and_mismatched_input(self):
        key = identifier()
        first = self.command("entry.create", {"kind": "income", "amount": "3"}, request_id=key)
        self.assertEqual(
            first, self.command("entry.create", {"kind": "income", "amount": "3"}, request_id=key)
        )
        self.assertEqual(self.query("entries")["total"], 1)
        with self.assertRaises(BusinessError):
            self.command("entry.create", {"kind": "income", "amount": "4"}, request_id=key)

    def test_same_amount_independent_records_survive(self):
        self.create("10.00", approved=True)
        self.create("10.00", approved=True)
        self.assertEqual(self.query("balance")["income_cents"], 2000)

    def test_concurrent_expenses_do_not_overdraw(self):
        self.create("100", approved=True)
        entries = [self.create("80", "expense") for _ in range(2)]
        for entry in entries:
            self.command("entry.submit", {"entry_id": entry, "version": 1})
        results = self.concurrently(
            *(
                lambda entry=entry: self.command(
                    "entry.review",
                    {"entry_id": entry, "version": 2, "decision": "approve"},
                    user="xuyan",
                )
                for entry in entries
            )
        )
        self.assertEqual(sum(isinstance(result, BusinessError) for result in results), 1)
        self.assertEqual(self.query("balance")["balance_cents"], 2000)

    def test_invitation_race_consumes_once(self):
        invite = self.command("invite.create", user="zhou")
        self.app.auth.register("other", "TestPassword!", "其他用户")
        other = self.app.auth.login("other", "TestPassword!")["token"]
        results = self.concurrently(
            lambda: self.command("invite.accept", {"token": invite["token"]}, user="guest"),
            lambda: self.app.command(
                other, "invite.accept", {"token": invite["token"]}, identifier()
            ),
        )
        self.assertEqual(sum(isinstance(result, BusinessError) for result in results), 1)
        self.assertEqual(sum(item["active"] for item in self.query("members")), 4)

    def test_invitation_failure_does_not_consume(self):
        invite = self.command("invite.create", user="zhou")
        with self.assertRaises(BusinessError):
            self.command("invite.accept", {"token": invite["token"]})
        self.command("invite.accept", {"token": invite["token"]}, user="guest")

    def test_invitation_retry_returns_original_receipt(self):
        invite = self.command("invite.create", user="zhou")
        key = identifier()
        joined = self.command(
            "invite.accept", {"token": invite["token"]}, user="guest", request_id=key
        )
        self.assertEqual(
            joined,
            self.command("invite.accept", {"token": invite["token"]}, user="guest", request_id=key),
        )

    def test_invitation_receipt_cannot_restore_exited_membership(self):
        invite = self.command("invite.create", user="zhou")
        key = identifier()
        self.command("invite.accept", {"token": invite["token"]}, user="guest", request_id=key)
        self.command("member.leave", user="guest")
        with self.assertRaises(BusinessError):
            self.command("invite.accept", {"token": invite["token"]}, user="guest", request_id=key)

    def test_created_book_log_belongs_to_new_book(self):
        book = self.command("book.create", {"name": "独立新账本"}, user="zhou")
        result = self.app.query(self.tokens["zhou"], "logs", {"book_id": book["book_id"]})
        self.assertEqual(result["items"][0]["action"], "book.create")

    def test_exit_and_succession_roll_back_together(self):
        with (
            patch.object(Context, "log", side_effect=RuntimeError("模拟提交前中断")),
            self.assertRaises(RuntimeError),
        ):
            self.command("member.leave", {"successor_id": self.member["lin"]}, user="zhou")
        members = self.query("members")
        self.assertTrue(all(item["active"] for item in members))
        self.assertNotIn(
            "admin", next(item["roles"] for item in members if item["id"] == self.member["lin"])
        )

    def test_settled_correction_versions_and_negative_balance(self):
        entry, _, grant = self.settled()
        result = self.command(
            "grant.use",
            {
                "entry_id": entry,
                "version": 3,
                "grant_id": grant,
                "amount": "400",
                "reason": "实际到账 400",
            },
        )
        self.assertEqual(result["balance_cents"], -5000)
        versions = self.query("settlements")[0]["versions"]
        self.assertEqual([item["snapshot"]["balance_cents"] for item in versions], [15000, -5000])
        self.assertEqual(self.query("detail", {"entry_id": entry})["state"], "approved")

    def test_grant_used_by_new_request_fails(self):
        entry, _, grant = self.settled()
        self.command(
            "grant.use",
            {"entry_id": entry, "version": 3, "grant_id": grant, "amount": "400", "reason": "核对"},
        )
        with self.assertRaises(BusinessError):
            self.command(
                "grant.use",
                {
                    "entry_id": entry,
                    "version": 4,
                    "grant_id": grant,
                    "amount": "399",
                    "reason": "再次操作",
                },
            )

    def test_grant_retry_is_exactly_once(self):
        entry, _, grant = self.settled()
        data = {
            "entry_id": entry,
            "version": 3,
            "grant_id": grant,
            "amount": "400",
            "reason": "核对",
        }
        key = identifier()
        first = self.command("grant.use", data, request_id=key)
        self.assertEqual(first, self.command("grant.use", data, request_id=key))
        self.assertEqual(len(self.query("settlements")[0]["versions"]), 2)

    def test_grant_race_allows_one_new_correction(self):
        entry, _, grant = self.settled()
        results = self.concurrently(
            *(
                lambda value=value: self.command(
                    "grant.use",
                    {
                        "entry_id": entry,
                        "version": 3,
                        "grant_id": grant,
                        "amount": value,
                        "reason": "并发核对",
                    },
                )
                for value in ["400", "450"]
            )
        )
        self.assertEqual(sum(isinstance(result, BusinessError) for result in results), 1)
        self.assertEqual(len(self.query("detail", {"entry_id": entry})["revisions"]), 2)

    def test_failed_correction_rolls_back_grant_and_revision(self):
        entry, _, grant = self.settled()
        with (
            patch(
                "shared_ledger.entries.refresh_settlements", side_effect=RuntimeError("模拟中断")
            ),
            self.assertRaises(RuntimeError),
        ):
            self.command(
                "grant.use",
                {
                    "entry_id": entry,
                    "version": 3,
                    "grant_id": grant,
                    "amount": "400",
                    "reason": "核对",
                },
            )
        detail = self.query("detail", {"entry_id": entry})
        self.assertEqual(len(detail["revisions"]), 1)
        self.assertIsNone(detail["grants"][0]["used_at"])
        self.assertEqual(self.query("balance")["balance_cents"], 15000)

    def test_wrong_recipient_and_self_grant_are_forbidden(self):
        entry, _, grant = self.settled()
        with self.assertRaises(BusinessError):
            self.command(
                "grant.use",
                {
                    "entry_id": entry,
                    "version": 3,
                    "grant_id": grant,
                    "amount": "400",
                    "reason": "核对",
                },
                user="xuyan",
            )
        with self.assertRaises(BusinessError):
            self.command(
                "grant.create",
                {"entry_id": entry, "version": 3, "grantee_id": self.member["zhou"]},
                user="zhou",
            )

    def test_unsettled_correction_replaces_atomically(self):
        entry = self.create(approved=True)
        proposal = self.command(
            "correction.request",
            {
                "entry_id": entry,
                "version": 3,
                "operation": "correct",
                "kind": "income",
                "amount": "400",
                "reason": "金额更正",
                "category_id": self.categories["共同存入"],
                "owner_id": self.member["lin"],
                "occurred_on": "2026-11-29",
                "participants": [],
            },
        )
        self.assertEqual(self.query("balance")["balance_cents"], 60000)
        self.command(
            "correction.review",
            {"application_id": proposal["application_id"], "decision": "approve"},
            user="xuyan",
        )
        self.assertEqual(self.query("balance")["balance_cents"], 40000)
        self.assertEqual(self.query("detail", {"entry_id": entry})["state"], "voided")

    def test_voiding_income_can_produce_negative_balance(self):
        entry = self.create(approved=True)
        self.create("450", "expense", approved=True)
        proposal = self.command(
            "correction.request",
            {"entry_id": entry, "version": 3, "operation": "void", "reason": "记录不实"},
        )
        self.command(
            "correction.review",
            {"application_id": proposal["application_id"], "decision": "approve"},
            user="xuyan",
        )
        self.assertEqual(self.query("balance")["balance_cents"], -45000)

    def test_member_exit_retains_history_and_revokes_cached_access(self):
        self.create(approved=True)
        self.command("member.leave")
        with self.assertRaises(BusinessError):
            self.query("entries")
        balance = self.query("balance", user="zhou")
        self.assertEqual(balance["balance_cents"], 60000)
        self.assertEqual(sum(item["active"] for item in self.query("members", user="zhou")), 2)

    def test_exit_retry_and_old_requests(self):
        key = identifier()
        first = self.command("member.leave", request_id=key)
        self.assertEqual(first, self.command("member.leave", request_id=key))
        with self.assertRaises(BusinessError):
            self.command("entry.create", {"kind": "income"})

    def test_tied_successor_requires_choice(self):
        with self.assertRaises(BusinessError):
            self.command("member.leave", user="zhou")
        self.command("member.leave", {"successor_id": self.member["lin"]}, user="zhou")
        members = self.query("members")
        self.assertIn(
            "admin", next(item["roles"] for item in members if item["id"] == self.member["lin"])
        )

    def test_unique_highest_net_successor(self):
        self.create("10", approved=True)
        result = self.command("member.leave", user="zhou")
        self.assertEqual(result["successor_id"], self.member["lin"])

    def test_stale_tied_successor_choice_is_rechecked(self):
        preview = self.query("exit_preview", user="zhou")
        self.assertEqual(len(preview["candidates"]), 2)
        self.create("10", approved=True)
        with self.assertRaises(BusinessError):
            self.command("member.leave", {"successor_id": self.member["xuyan"]}, user="zhou")
        result = self.command("member.leave", {"successor_id": self.member["lin"]}, user="zhou")
        self.assertEqual(result["successor_id"], self.member["lin"])

    def test_last_member_cannot_leave(self):
        self.command("member.leave")
        self.command("member.leave", user="xuyan")
        with self.assertRaises(BusinessError):
            self.command("member.leave", user="zhou")

    def test_budget_uniqueness_and_database_immutability(self):
        self.command("budget.create", {"month": "2026-11", "amount": "100"}, user="zhou")
        with self.assertRaises(BusinessError):
            self.command("budget.create", {"month": "2026-11", "amount": "200"}, user="zhou")
        for sql in ("UPDATE budgets SET cents=1", "DELETE FROM budgets"):
            with (
                self.subTest(sql=sql),
                self.app.database.transaction() as connection,
                self.assertRaises(sqlite3.IntegrityError),
            ):
                connection.execute(sql)

    def test_budget_recomputes_usage(self):
        self.command("budget.create", {"month": "2026-11", "amount": "100"}, user="zhou")
        self.create("100", approved=True)
        self.create("80", "expense", approved=True)
        budget = self.query("budgets")[0]
        self.assertEqual((budget["used_cents"], budget["warning"]), (8000, "near"))

    def test_cross_book_reference_is_rejected(self):
        other = self.command("book.create", {"name": "另一账本"})
        category = self.app.query(self.tokens["lin"], "categories", {"book_id": other["book_id"]})[
            0
        ]
        with self.assertRaises(BusinessError):
            self.command("entry.create", {"kind": category["kind"], "category_id": category["id"]})

    def test_guest_cannot_read_or_create_invite(self):
        with self.assertRaises(BusinessError):
            self.query("balance", user="guest")
        with self.assertRaises(BusinessError):
            self.command("invite.create")

    def test_filter_intersection_and_reversed_bounds(self):
        self.create("600", approved=True)
        self.create("450", "expense", approved=True)
        results = self.query(
            "entries",
            {
                "category_id": self.categories["住宿"],
                "owner_id": self.member["lin"],
                "start": "2026-11-01",
                "end": "2026-11-30",
                "minimum": "400",
                "maximum": "500",
            },
        )
        self.assertEqual(results["total"], 1)
        with self.assertRaises(BusinessError):
            self.query("entries", {"minimum": "500", "maximum": "400"})
        self.assertEqual(self.query("entries", {"start": "2027-01-01"})["total"], 0)

    def test_statistics_use_business_owner(self):
        self.create("600", approved=True, owner=self.member["zhou"])
        stats = self.query("statistics")
        self.assertEqual(stats["members"][0]["id"], self.member["zhou"])
        self.assertEqual(sum(item["income_cents"] for item in stats["categories"]), 60000)

    def test_csv_consent_invalid_and_duplicate_records(self):
        csv = (
            "source_id,kind,amount,category,date,note\n"
            "a,expense,10,交通,2026-11-29,车费\n"
            "b,expense,20001,交通,2026-11-29,超限"
        )
        payload = {"source": "本人账单", "csv": csv, "consent": True}
        self.assertEqual(self.query("import_preview", payload)["valid"], 1)
        self.assertEqual(self.command("import.commit", payload)["imported"], 1)
        self.assertEqual(self.command("import.commit", payload)["imported"], 0)
        self.assertEqual(self.query("entries")["items"][0]["state"], "draft")
        self.assertEqual(self.query("balance")["balance_cents"], 0)
        with self.assertRaises(BusinessError):
            self.command("import.commit", {**payload, "consent": False})

    def test_plan_progress_and_invalid_dates(self):
        self.create("600", approved=True)
        self.command(
            "plan.create",
            {"name": "旅行", "amount": "1000", "start_on": "2026-11-01", "due_on": "2026-12-31"},
            user="zhou",
        )
        self.assertEqual(self.query("plans")[0]["percent"], 60)
        with self.assertRaises(BusinessError):
            self.command(
                "plan.create",
                {
                    "name": "日期错误",
                    "amount": "100",
                    "start_on": "2026-12-31",
                    "due_on": "2026-11-01",
                },
                user="zhou",
            )

    def test_logs_distinguish_rejection_without_leaking_tokens(self):
        self.command("invite.create", user="zhou")
        with self.assertRaises(BusinessError):
            self.command("invite.create")
        logs = self.query("logs", user="zhou")["items"]
        self.assertEqual(logs[0]["outcome"], "rejected")
        self.assertNotIn('"token":', json.dumps(logs))
        with self.assertRaises(BusinessError):
            self.query("logs")

    def test_partial_invitation_write_is_rolled_back(self):
        invite = self.command("invite.create", user="zhou")
        original = Context.log

        def fail(context, book_id, action, outcome, details):
            if action == "invite.accept" and outcome == "success":
                raise RuntimeError("模拟返回前中断")
            return original(context, book_id, action, outcome, details)

        with patch.object(Context, "log", fail), self.assertRaises(RuntimeError):
            self.command("invite.accept", {"token": invite["token"]}, user="guest")
        self.assertEqual(len(self.query("members")), 3)
        self.command("invite.accept", {"token": invite["token"]}, user="guest")


if __name__ == "__main__":
    unittest.main()
