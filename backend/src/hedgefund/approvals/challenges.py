"""Issues single-use challenges and accepts signed answers to them."""

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from hedgefund.approvals.encoding import encode_base64url
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import SignedAction, signature_is_valid, signing_message
from hedgefund.db.approvals import ApprovalRepository, StoredChallenge
from hedgefund.db.devices import DeviceRepository

CHALLENGE_LIFETIME = timedelta(minutes=2)
NONCE_BYTES = 32


@dataclass(frozen=True)
class Challenge:
    nonce: str
    action: SignedAction
    expires_at: datetime


class SignedActions:
    """Both methods must run inside the caller's transaction.

    That ties using up a nonce to the effect it authorizes: both happen or neither.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._approvals = ApprovalRepository(connection)
        self._devices = DeviceRepository(connection)

    def issue(
        self, device_id: UUID, action: SignedAction, now: datetime, *, until: datetime | None = None
    ) -> Challenge:
        expires_at = now + CHALLENGE_LIFETIME
        if until is not None:
            expires_at = min(expires_at, until)
        nonce = encode_base64url(secrets.token_bytes(NONCE_BYTES))
        self._approvals.add_challenge(
            StoredChallenge(
                nonce=nonce,
                device_id=device_id,
                purpose=action.purpose,
                subject=action.subject,
                digest=action.digest,
                decision=action.decision,
                expires_at=expires_at,
            )
        )
        return Challenge(nonce, action, expires_at)

    def redeem(
        self, device_id: UUID, action: SignedAction, nonce: str, signature: str, now: datetime
    ) -> None:
        """Use up a challenge, or refuse. `action` must describe the present state."""
        device = self._devices.get(device_id)
        if device is None or not device.is_active:
            raise RefusedError(Refusal.DEVICE_REVOKED)
        stored = self._approvals.challenge(nonce)
        if stored is None or stored.device_id != device_id:
            raise RefusedError(Refusal.CHALLENGE_NOT_FOUND)
        if stored.consumed_at is not None:
            raise RefusedError(Refusal.CHALLENGE_USED)
        if now >= stored.expires_at:
            raise RefusedError(Refusal.CHALLENGE_EXPIRED)
        issued_for = (stored.purpose, stored.subject, stored.digest, stored.decision)
        if issued_for != (action.purpose, action.subject, action.digest, action.decision):
            raise RefusedError(Refusal.CHALLENGE_MISMATCH)
        if not signature_is_valid(device.public_key, signing_message(action, nonce), signature):
            raise RefusedError(Refusal.SIGNATURE_INVALID)
        self._approvals.consume_challenge(nonce, signature, now)
