import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate

NOW = datetime(2026, 1, 5, 14, 0, tzinfo=UTC)


@pytest.fixture
def now() -> datetime:
    return NOW


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()
