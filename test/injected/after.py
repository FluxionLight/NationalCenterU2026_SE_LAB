"""Corrected isolated examples corresponding to the three injected defects."""

import secrets
import subprocess
import sys

from shared_ledger.auth import password_hash


def weak_password_digest(password):
    """Use a deliberately expensive password KDF with a per-user salt in production."""
    salt = secrets.token_hex(16)
    return {"salt": salt, "digest": password_hash(password, salt)}


def nullable_amount(record=None):
    """Reject absent data before looking up its fields."""
    if record is None:
        raise ValueError("record is required")
    return record["amount"]


def shell_echo(value):
    """Pass input as a single argument instead of shell syntax."""
    return subprocess.run(
        [sys.executable, "-c", "import sys; print(sys.argv[1])", value],
        capture_output=True,
        check=False,
    )
