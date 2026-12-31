import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from hedgefund.db.connection import connect, transaction
from hedgefund.db.facts import ConflictingFactError, FactRepository
from hedgefund.db.migrate import Migration, MigrationError, load_migrations, migrate
from hedgefund.domain.research import Fact


def make_fact(now: datetime, **changes: object) -> Fact:
    values: dict[str, object] = {
        "id": "test:ACME:revenue:2025",
        "symbol": "ACME",
        "source": "test",
        "metric": "revenue",
        "value": Decimal("123.4500"),
        "unit": "USD",
        "published_at": now - timedelta(days=1),
        "retrieved_at": now,
    }
    return Fact.model_validate(values | changes)


def test_transaction_rolls_back_every_change(database: sqlite3.Connection) -> None:
    database.execute("CREATE TABLE sample (n INTEGER)")
    with pytest.raises(RuntimeError), transaction(database):
        database.execute("INSERT INTO sample VALUES (1)")
        raise RuntimeError
    assert database.execute("SELECT count(*) FROM sample").fetchone()[0] == 0


def test_connect_creates_missing_folders(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "fund.db"
    connect(path).close()
    assert path.exists()


def test_migrations_apply_once(database: sqlite3.Connection) -> None:
    assert migrate(database) == ()
    applied = {row["name"] for row in database.execute("SELECT name FROM schema_migrations")}
    assert applied == {migration.name for migration in load_migrations()}


def test_edited_migration_is_rejected() -> None:
    connection = connect(":memory:")
    migrate(connection, (Migration("0001.sql", "CREATE TABLE a (n INTEGER);"),))
    with pytest.raises(MigrationError, match="changed"):
        migrate(connection, (Migration("0001.sql", "CREATE TABLE b (n INTEGER);"),))
    connection.close()


def test_failed_migration_leaves_nothing_behind() -> None:
    connection = connect(":memory:")
    broken = Migration("0001.sql", "CREATE TABLE a (n INTEGER);\nINSERT INTO missing VALUES (1);")
    with pytest.raises(sqlite3.OperationalError):
        migrate(connection, (broken,))
    assert connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'a'").fetchone() is None
    connection.close()


def test_incomplete_migration_is_rejected() -> None:
    connection = connect(":memory:")
    with pytest.raises(MigrationError, match="incomplete"):
        migrate(connection, (Migration("0001.sql", "CREATE TABLE a (n INTEGER)"),))
    connection.close()


def test_fact_round_trips_exactly(database: sqlite3.Connection, now: datetime) -> None:
    repository = FactRepository(database)
    fact = make_fact(now)
    assert repository.add_many([fact]) == 1
    assert repository.get(fact.id) == fact


def test_collecting_a_fact_again_is_harmless(database: sqlite3.Connection, now: datetime) -> None:
    repository = FactRepository(database)
    fact = make_fact(now)
    repository.add_many([fact])
    assert repository.add_many([make_fact(now, retrieved_at=now + timedelta(days=1))]) == 0
    assert repository.get(fact.id) == fact


def test_conflicting_fact_stores_nothing(database: sqlite3.Connection, now: datetime) -> None:
    repository = FactRepository(database)
    repository.add_many([make_fact(now)])
    with pytest.raises(ConflictingFactError):
        repository.add_many([make_fact(now, id="new"), make_fact(now, value=Decimal(9))])
    assert repository.get("new") is None


def test_facts_cannot_be_updated(database: sqlite3.Connection, now: datetime) -> None:
    FactRepository(database).add_many([make_fact(now)])
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        database.execute("UPDATE facts SET value = '1'")


def test_facts_from_the_future_are_hidden(database: sqlite3.Connection, now: datetime) -> None:
    repository = FactRepository(database)
    visible = make_fact(now)
    unpublished = make_fact(now, id="later", published_at=now + timedelta(seconds=1))
    uncollected = make_fact(now, id="late", retrieved_at=now + timedelta(seconds=1))
    repository.add_many([visible, unpublished, uncollected])
    assert repository.for_symbol("ACME", known_by=now) == (visible,)
