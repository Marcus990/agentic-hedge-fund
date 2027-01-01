from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from api_support import PRACTICE, Backend, FakeClock, Phone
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
def pair_client(backend: Backend) -> Callable[[Phone], TestClient]:
    """Pairs a phone and returns a client that sends its token."""

    def pair(phone: Phone) -> TestClient:
        with backend() as needs:
            code = needs.pairing.create_code().code
            paired = needs.pairing.pair(code=code, name="Phone", public_key=phone.public_key)
        client = TestClient(
            create_app(backend),
            headers={"Authorization": f"Bearer {paired.token}"},
            raise_server_exceptions=False,
        )
        client.params = PRACTICE  # type: ignore[assignment]
        return client

    return pair


@pytest.fixture
def client(pair_client: Callable[[Phone], TestClient], phone: Phone) -> TestClient:
    return pair_client(phone)
