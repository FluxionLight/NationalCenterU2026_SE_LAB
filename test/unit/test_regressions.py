"""Reproduce real input bugs through the production application boundary."""

import pytest

from shared_ledger.domain import BusinessError, digest, identifier, text


@pytest.mark.parametrize("payload", [[], False, 0, ""])
def test_d01_false_query_payload_rejected(ledger, payload):
    app, _, tokens = ledger
    with pytest.raises(BusinessError):
        app.query(tokens["zhou"], "books", payload)


@pytest.mark.parametrize("field", ["state", "kind", "owner_id", "category_id"])
def test_d01_non_scalar_filters_rejected(ledger, field):
    app, info, tokens = ledger
    with pytest.raises(BusinessError):
        app.query(tokens["zhou"], "entries", {"book_id": info["book_id"], field: {"x": 1}})


def test_d01_invalid_command_kind(ledger):
    app, info, tokens = ledger
    with pytest.raises(BusinessError):
        app.command(
            tokens["zhou"], "entry.create", {"book_id": info["book_id"], "kind": []}, identifier()
        )


@pytest.mark.parametrize("value", ["\ud800", "\udfff", "prefix\ud800suffix"])
def test_d02_text_rejects_unpaired_surrogates(value):
    with pytest.raises(BusinessError):
        text(value, "备注")


def test_d02_digest_rejects_invalid_unicode():
    with pytest.raises(BusinessError):
        digest("\ud800")


def test_d02_password_unicode(ledger):
    app, _, _ = ledger
    with pytest.raises(BusinessError):
        app.auth.login("zhou", "\ud800abcdefg")


def test_d02_command_unicode(ledger):
    app, _, tokens = ledger
    with pytest.raises(BusinessError):
        app.command(tokens["zhou"], "book.create", {"name": "\ud800"}, identifier())
    assert app.database.integrity() == {"integrity": "ok", "foreign_key_errors": 0}


def test_d03_oversized_csv_header_is_business_error(ledger):
    app, info, tokens = ledger
    with pytest.raises(BusinessError):
        app.query(
            tokens["zhou"],
            "import_preview",
            {
                "book_id": info["book_id"],
                "source": "edge",
                "csv": "x" * 131073
                + ",kind,amount,category,date,note\na,income,1,共同存入,2026-12-14,n",
            },
        )


def test_d03_duplicate_csv_headers_rejected(ledger):
    app, info, tokens = ledger
    with pytest.raises(BusinessError):
        app.query(
            tokens["zhou"],
            "import_preview",
            {
                "book_id": info["book_id"],
                "source": "edge",
                "csv": "source_id,kind,amount,category,date,note,note\n"
                "a,income,1,共同存入,2026-12-14,x,y",
            },
        )
