"""Storage for pairing codes and paired devices."""

import sqlite3
from uuid import UUID

from hedgefund.domain.base import DomainModel, UtcDatetime


class StoredPairingCode(DomainModel):
    code_hash: str
    expires_at: UtcDatetime
    failed_attempts: int = 0
    used_at: UtcDatetime | None = None


class Device(DomainModel):
    """A paired phone. The token hash is left out so it cannot leak by accident."""

    id: UUID
    name: str
    public_key: str
    paired_at: UtcDatetime
    revoked_at: UtcDatetime | None = None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class DeviceRepository:
    """Plain reads and writes. Callers choose the transaction."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def replace_code(self, code: StoredPairingCode) -> None:
        """Store a code and drop every earlier one, so at most one can work."""
        self._connection.execute("DELETE FROM pairing_codes")
        self._connection.execute(
            "INSERT INTO pairing_codes (code_hash, expires_at) VALUES (?, ?)",
            (code.code_hash, code.expires_at.isoformat()),
        )

    def current_code(self) -> StoredPairingCode | None:
        row = self._connection.execute("SELECT * FROM pairing_codes").fetchone()
        return None if row is None else StoredPairingCode.model_validate(dict(row))

    def count_failed_attempt(self) -> None:
        self._connection.execute("UPDATE pairing_codes SET failed_attempts = failed_attempts + 1")

    def mark_code_used(self, used_at: UtcDatetime) -> None:
        self._connection.execute("UPDATE pairing_codes SET used_at = ?", (used_at.isoformat(),))

    def add(self, device: Device, token_hash: str) -> None:
        self._connection.execute(
            "INSERT INTO devices (id, name, public_key, token_hash, paired_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                str(device.id),
                device.name,
                device.public_key,
                token_hash,
                device.paired_at.isoformat(),
            ),
        )

    def get(self, device_id: UUID) -> Device | None:
        return self._one("SELECT * FROM devices WHERE id = ?", str(device_id))

    def by_token_hash(self, token_hash: str) -> Device | None:
        return self._one("SELECT * FROM devices WHERE token_hash = ?", token_hash)

    def all(self) -> tuple[Device, ...]:
        rows = self._connection.execute("SELECT * FROM devices ORDER BY rowid DESC")
        return tuple(_device(row) for row in rows)

    def revoke(self, device_id: UUID, revoked_at: UtcDatetime) -> None:
        """Revoke a device. Doing it again changes nothing."""
        self._connection.execute(
            "UPDATE devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (revoked_at.isoformat(), str(device_id)),
        )

    def _one(self, sql: str, value: str) -> Device | None:
        row = self._connection.execute(sql, (value,)).fetchone()
        return None if row is None else _device(row)


def _device(row: sqlite3.Row) -> Device:
    return Device.model_validate({name: row[name] for name in Device.model_fields})
