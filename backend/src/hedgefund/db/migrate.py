"""Applies numbered SQL migrations once each, in order."""

import hashlib
import sqlite3
from dataclasses import dataclass
from importlib.resources import files

from hedgefund.db.connection import transaction


class MigrationError(RuntimeError):
    """The database history does not match the migration files."""


@dataclass(frozen=True)
class Migration:
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def load_migrations() -> tuple[Migration, ...]:
    directory = files("hedgefund.db") / "migrations"
    found = [
        Migration(entry.name, entry.read_text(encoding="utf-8"))
        for entry in directory.iterdir()
        if entry.name.endswith(".sql")
    ]
    return tuple(sorted(found, key=lambda migration: migration.name))


def _statements(sql: str) -> list[str]:
    statements: list[str] = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statements.append(buffer)
            buffer = ""
    if buffer.strip():
        raise MigrationError("a migration ends with an incomplete statement")
    return statements


def migrate(
    connection: sqlite3.Connection, migrations: tuple[Migration, ...] | None = None
) -> tuple[str, ...]:
    """Apply pending migrations and return their names."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "name TEXT PRIMARY KEY, checksum TEXT NOT NULL, "
        "applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP) STRICT"
    )
    applied = {
        row["name"]: row["checksum"]
        for row in connection.execute("SELECT name, checksum FROM schema_migrations")
    }
    newly_applied: list[str] = []
    for migration in load_migrations() if migrations is None else migrations:
        if migration.name in applied:
            if applied[migration.name] != migration.checksum:
                raise MigrationError(f"{migration.name} changed after it was applied")
            continue
        with transaction(connection):
            for statement in _statements(migration.sql):
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations (name, checksum) VALUES (?, ?)",
                (migration.name, migration.checksum),
            )
        newly_applied.append(migration.name)
    return tuple(newly_applied)
