"""Boundary and property checks for shared monetary and text input rules."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from shared_ledger.domain import (
    BusinessError,
    amount,
    day,
    digest,
    equal_shares,
    integer,
    money,
    month,
    text,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", 0),
        ("0.0", 0),
        ("0.01", 1),
        ("1", 100),
        ("1.2", 120),
        ("1.23", 123),
        ("19999.99", 1999999),
        ("20000", 2000000),
        ("20000.00", 2000000),
        ("10.10", 1010),
    ],
)
def test_money_valid_boundaries(value, expected):
    assert money(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        1,
        1.25,
        [],
        {},
        "",
        "-1",
        "+1",
        "01",
        "1.",
        ".5",
        "0.001",
        "20000.01",
        "20001",
        "100000",
        "NaN",
        "1e3",
        " 1",
        "1 ",
        "一",
    ],
)
def test_money_invalid_boundaries(value):
    with pytest.raises(BusinessError):
        money(value)


@settings(max_examples=100, derandomize=True)
@given(st.integers(min_value=0, max_value=2000000))
def test_money_format_roundtrip(cents):
    assert money(amount(cents)) == cents


@settings(max_examples=100, derandomize=True)
@given(st.integers(min_value=0, max_value=2000000), st.integers(min_value=1, max_value=20))
def test_equal_shares_conserves_exact_amount(cents, count):
    shares = equal_shares(cents, [str(number) for number in range(count)])
    assert sum(shares.values()) == cents
    assert max(shares.values()) - min(shares.values()) <= 1


@pytest.mark.parametrize("members", [[], ["a", "a"]])
def test_invalid_participants(members):
    with pytest.raises(BusinessError):
        equal_shares(1, members)


@pytest.mark.parametrize("value", [None, "2026-02-29", "2026-1-1", "2026-13-01"])
def test_invalid_dates(value):
    with pytest.raises(BusinessError):
        day(value)


@pytest.mark.parametrize("value", [None, "2026-00", "2026-13", "2026-1"])
def test_invalid_months(value):
    with pytest.raises(BusinessError):
        month(value)


def test_valid_date_month_and_negative_display():
    assert day("2024-02-29") == "2024-02-29"
    assert month("2026-12") == "2026-12"
    assert amount(-50) == "-0.50"


@pytest.mark.parametrize("value", [True, 0, 201, "1"])
def test_integer_boundaries(value):
    with pytest.raises(BusinessError):
        integer(value, "页长", 1, 200)


@pytest.mark.parametrize("value", [None, "", "a\x00", "a" * 501])
def test_text_invalid(value):
    with pytest.raises(BusinessError):
        text(value, "备注", 500)


def test_text_keeps_valid_unicode_and_optional_blank():
    assert text("  中文😀  ", "备注") == "中文😀"
    assert text("\n\t", "备注", optional=True) == ""
    assert len(digest("valid令牌")) == 64
    assert integer(1, "页长", 1, 200) == 1
