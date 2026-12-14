"""Reusable authenticated data and a real loopback HTTP test client."""

import json
import shutil
import threading
from http.client import HTTPConnection

import pytest

from shared_ledger.application import Application
from shared_ledger.demo import DEMO_PASSWORD, seed
from shared_ledger.server import LedgerServer


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """Prepare a stable fixture once; each test receives an independent copy."""
    path = tmp_path_factory.mktemp("ledger-template") / "base.db"
    app = Application(path)
    info = seed(app)
    tokens = {
        name: app.auth.login(name, DEMO_PASSWORD)["token"] for name in ("zhou", "lin", "xuyan")
    }
    with app.database.connect() as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return path, info, tokens


@pytest.fixture
def ledger(template, tmp_path):
    """Return application, book metadata and three independent role sessions."""
    source, info, tokens = template
    destination = tmp_path / "case.db"
    shutil.copyfile(source, destination)
    return Application(destination), info.copy(), tokens.copy()


@pytest.fixture
def http(ledger):
    """Run production handlers on a random port for each integration check."""
    app, info, tokens = ledger
    server = LedgerServer(app, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(route, data, user="zhou", token=None):
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        connection.request(
            "POST",
            route,
            json.dumps(data, ensure_ascii=True),
            {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + (token if token is not None else tokens[user]),
            },
        )
        response = connection.getresponse()
        status, body = response.status, json.loads(response.read())
        connection.close()
        return status, body

    yield request, app, info, tokens
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
