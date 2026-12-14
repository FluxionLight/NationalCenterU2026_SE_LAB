"""Intentionally defective, isolated examples; never imported by the application."""

import hashlib
import subprocess


def weak_password_digest(password):
    """INJ-01: use a fast weak hash for a password."""
    return hashlib.md5(password.encode("utf-8")).hexdigest()


def nullable_amount():
    """INJ-02: dereference a missing record."""
    record = None
    return record["amount"]


def shell_echo(value):
    """INJ-03: concatenate input into a shell command."""
    return subprocess.run("echo " + value, shell=True, capture_output=True, check=False)
