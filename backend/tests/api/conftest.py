from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.api.app import create_app
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate


@pytest.fixture
def clock(now: datetime) -> FakeClock:
    return FakeClock(now)


@pytest.fixture
def backend(tmp_path: Path, clock: FakeClock) -> Backend:
    path = tmp_path / "fund.db"
    with closing(connect(path)) as connection:
        migrate(connection)
    return Backend(path, clock)


@pytest.fixture
def anonymous(backend: Backend) -> TestClient:
    return TestClient(create_app(backend), raise_server_exceptions=False)


@pytest.fixture
def phone() -> Phone:
    return Phone()


@pytest.fixture
def client(backend: Backend, phone: Phone) -> TestClient:
    """A client that sends the token of `phone`, which is paired."""
    with backend() as needs:
        paired = needs.pairing.pair(
            code=needs.pairing.create_code().code, name="Test phone", public_key=phone.public_key
        )
    return TestClient(
        create_app(backend),
        headers={"Authorization": f"Bearer {paired.token}"},
        raise_server_exceptions=False,
    )
