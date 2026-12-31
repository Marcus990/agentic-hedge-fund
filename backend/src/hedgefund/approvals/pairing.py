"""Pairs phones with the Mac and recognizes them afterwards.

A code is created on the Mac, so pairing proves access to it. Guessing is limited
per code rather than per address, because every phone reaches the API through the
same local proxy.
"""

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from hedgefund.approvals.encoding import decode_public_key
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.clock import Clock
from hedgefund.db.connection import transaction
from hedgefund.db.devices import Device, DeviceRepository, StoredPairingCode

CODE_LIFETIME = timedelta(minutes=5)
MAX_FAILED_ATTEMPTS = 5
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L
_CODE_LENGTH = 10


@dataclass(frozen=True)
class PairingCode:
    code: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class PairedDevice:
    device: Device
    token: str = field(repr=False)


def _hash(secret: str) -> str:
    """Plain SHA-256 is enough: tokens have 256 random bits and codes live minutes."""
    return hashlib.sha256(secret.encode()).hexdigest()


def _normalize(code: str) -> str:
    return code.replace("-", "").replace(" ", "").upper()


class PairingService:
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        self._connection = connection
        self._clock = clock
        self._devices = DeviceRepository(connection)

    def create_code(self) -> PairingCode:
        """Create the only valid pairing code. Call this from the Mac, never the API."""
        code = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH))
        expires_at = self._clock.now() + CODE_LIFETIME
        with transaction(self._connection):
            self._devices.replace_code(
                StoredPairingCode(code_hash=_hash(code), expires_at=expires_at)
            )
        middle = _CODE_LENGTH // 2
        return PairingCode(f"{code[:middle]}-{code[middle:]}", expires_at)

    def pair(self, *, code: str, name: str, public_key: str) -> PairedDevice:
        """Exchange a code for a token that is returned once and never stored."""
        decode_public_key(public_key)
        token = secrets.token_urlsafe(32)
        with transaction(self._connection):
            now = self._clock.now()
            refusal = self._try_code(code, now)
            if refusal is None:
                device = Device(id=uuid4(), name=name, public_key=public_key, paired_at=now)
                self._devices.mark_code_used(now)
                self._devices.add(device, _hash(token))
        # Raised after the commit, so a failed attempt stays counted.
        if refusal is not None:
            raise RefusedError(refusal)
        return PairedDevice(device, token)

    def _try_code(self, code: str, now: datetime) -> Refusal | None:
        stored = self._devices.current_code()
        if stored is None or stored.used_at is not None or now >= stored.expires_at:
            return Refusal.PAIRING_CODE_INVALID
        if stored.failed_attempts >= MAX_FAILED_ATTEMPTS:
            return Refusal.PAIRING_LOCKED
        if not hmac.compare_digest(stored.code_hash, _hash(_normalize(code))):
            self._devices.count_failed_attempt()
            return Refusal.PAIRING_CODE_INVALID
        return None

    def authenticate(self, token: str) -> Device | None:
        device = self._devices.by_token_hash(_hash(token))
        return device if device is not None and device.is_active else None

    def devices(self) -> tuple[Device, ...]:
        return self._devices.all()

    def revoke(self, device_id: UUID) -> None:
        with transaction(self._connection):
            if self._devices.get(device_id) is None:
                raise RefusedError(Refusal.DEVICE_NOT_FOUND)
            self._devices.revoke(device_id, self._clock.now())
