"""Controlled execution checks for the explicitly injected defect examples."""

import importlib.util
from pathlib import Path

import pytest


def load(name):
    path = Path(__file__).resolve().parents[1] / "injected" / f"{name}.py"
    spec = importlib.util.spec_from_file_location("injected_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_weak_hash_replaced_by_random_salted_kdf():
    old, fixed = load("before"), load("after")
    assert len(old.weak_password_digest("fixture")) == 32
    first, second = fixed.weak_password_digest("fixture"), fixed.weak_password_digest("fixture")
    assert len(first["digest"]) == 64
    assert first["salt"] != second["salt"] and first["digest"] != second["digest"]


def test_null_dereference_replaced_by_explicit_guard():
    old, fixed = load("before"), load("after")
    with pytest.raises(TypeError):
        old.nullable_amount()
    with pytest.raises(ValueError):
        fixed.nullable_amount()
    assert fixed.nullable_amount({"amount": 1}) == 1


def test_shell_metacharacters_become_literal_argument():
    old, fixed = load("before"), load("after")
    value = "literal && echo INJECTED"
    assert b"INJECTED" in old.shell_echo(value).stdout.splitlines()
    assert fixed.shell_echo(value).stdout.decode().strip() == value
