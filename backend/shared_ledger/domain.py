"""Value objects and validation shared by interactive and imported records."""

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any


class BusinessError(Exception):
    """A user-correctable failure with a stable code and HTTP status."""

    def __init__(self, message: str, code: str = "invalid", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


class Role(StrEnum):
    """Roles are local to a ledger and can be combined."""

    MEMBER = "member"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class EntryState(StrEnum):
    """The six states of an entry's review lifecycle."""

    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    VOIDED = "voided"


EDITABLE = {EntryState.DRAFT, EntryState.REJECTED, EntryState.WITHDRAWN}
ROLES = {role.value for role in Role}
KINDS = {"income", "expense"}


def require(condition: bool, message: str, code: str = "invalid", status: int = 400):
    """Raise a business failure when an invariant is not satisfied."""
    if not condition:
        raise BusinessError(message, code, status)


def now() -> str:
    """Use an unambiguous timestamp in storage and audit records."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def identifier() -> str:
    """Generate a collision-resistant identifier without leaking row counts."""
    return secrets.token_hex(12)


def digest(value: str) -> str:
    """Hash session and invitation bearer secrets before lookup."""
    return hashlib.sha256(utf8(value, "令牌或请求内容")).hexdigest()


def utf8(value: Any, label: str) -> bytes:
    """Reject unpaired surrogates before hashing or sending text to SQLite."""
    require(isinstance(value, str), f"{label}必须是文本")
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise BusinessError(f"{label}包含无效 Unicode 字符") from error


def encode(value: Any) -> str:
    """Serialize stable JSON for request fingerprints and immutable snapshots."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def text(value: Any, label: str, maximum: int = 200, *, optional: bool = False) -> str:
    """Validate text length and reject control characters."""
    require(isinstance(value, str), f"{label}必须是文本")
    utf8(value, label)
    result = value.strip()
    require(optional or bool(result), f"请填写{label}")
    require(len(result) <= maximum, f"{label}不能超过 {maximum} 个字符")
    require(
        not any(ord(char) < 32 and char not in "\n\t" for char in result),
        f"{label}包含非法控制字符",
    )
    return result


def money(value: Any) -> int:
    """Convert a plain decimal input into integer cents, without rounding."""
    require(isinstance(value, str), "金额请使用十进制文本")
    require(
        bool(re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?", value)),
        "金额须为非负十进制数，最多两位小数",
    )
    whole, _, fraction = value.partition(".")
    require(len(whole) <= 5, "单笔金额不能超过 20000 元")
    cents = int(whole) * 100 + int(fraction.ljust(2, "0") or "0")
    require(cents <= 2_000_000, "单笔金额不能超过 20000 元")
    return cents


def amount(cents: int) -> str:
    """Format a computed amount, including a legitimate negative balance."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def day(value: Any) -> str:
    """Validate a calendar date and require canonical YYYY-MM-DD form."""
    require(isinstance(value, str), "日期必须是 YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise BusinessError("日期无效，请使用 YYYY-MM-DD") from exc
    require(parsed.isoformat() == value, "日期必须是 YYYY-MM-DD")
    return value


def month(value: Any) -> str:
    """Validate a monthly budget key."""
    require(
        isinstance(value, str) and bool(re.fullmatch(r"\d{4}-\d{2}", value)), "月份必须是 YYYY-MM"
    )
    day(f"{value}-01")
    return value


def integer(value: Any, label: str, minimum: int = 1, maximum: int = 100_000) -> int:
    """Validate version numbers and pagination without accepting booleans."""
    require(isinstance(value, int) and not isinstance(value, bool), f"{label}必须是整数")
    require(minimum <= value <= maximum, f"{label}超出允许范围")
    return value


def equal_shares(cents: int, participants: list[str]) -> dict[str, int]:
    """Split exact cents evenly, allocating remainder in stable member-ID order."""
    require(bool(participants), "支出至少需要一名参与成员")
    members = sorted(set(participants))
    require(len(members) == len(participants), "参与成员不能重复")
    base, remainder = divmod(cents, len(members))
    return {member: base + int(index < remainder) for index, member in enumerate(members)}


@dataclass(frozen=True)
class Member:
    """Current or historical ledger membership."""

    id: str
    book_id: str
    user_id: str
    roles: frozenset[str]
    active: bool

    @classmethod
    def from_row(cls, row):
        """Reconstruct membership while preserving its immutable identity."""
        return cls(
            row["id"],
            row["book_id"],
            row["user_id"],
            frozenset(json.loads(row["roles"])),
            bool(row["active"]),
        )

    def can(self, role: Role) -> bool:
        """An administrator does not automatically become an ordinary reviewer."""
        return self.active and role.value in self.roles


@dataclass(frozen=True)
class RevisionInput:
    """Validated data that can be stored as an immutable entry revision."""

    kind: str
    cents: int | None
    category_id: str | None
    owner_id: str | None
    occurred_on: str | None
    note: str
    participants: tuple[str, ...]

    def as_dict(self) -> dict:
        """Convert a revision to a persistable payload."""
        return {
            "kind": self.kind,
            "cents": self.cents,
            "category_id": self.category_id,
            "owner_id": self.owner_id,
            "occurred_on": self.occurred_on,
            "note": self.note,
            "participants": list(self.participants),
        }


def public_error(error: BusinessError) -> dict:
    """Expose only stable validation messages to the interface."""
    return {"error": str(error), "code": error.code}
