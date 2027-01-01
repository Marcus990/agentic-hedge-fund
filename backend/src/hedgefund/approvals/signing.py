"""The message a phone signs, and how a signature is checked. See docs/API.md."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA256

from hedgefund.approvals.encoding import decode_base64url, decode_public_key

DOMAIN = "agentic-hedge-fund/signed-action/v1"
SIGNATURE_BYTES = 64
_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


class Purpose(StrEnum):
    ORDER_APPROVAL = "order-approval"
    KILL_SWITCH_OFF = "kill-switch-off"
    PREFERENCES_CHANGE = "preferences-change"
    POSITION_CLOSE = "position-close"
    LIVE_TRADING_ON = "live-trading-on"


@dataclass(frozen=True)
class SignedAction:
    """What is agreed to. `digest` fingerprints the exact content shown on the phone."""

    purpose: Purpose
    subject: str
    digest: str
    decision: str


def plain_decimal(value: Decimal) -> str:
    """Write a decimal without an exponent or trailing zeros, as ticket digests do."""
    return f"{value.normalize():f}"


def content_digest(content: Mapping[str, object]) -> str:
    """SHA-256 of canonical JSON: sorted keys, no spaces, UTF-8 left unescaped."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def signing_message(action: SignedAction, nonce: str) -> bytes:
    """Six lines. The first two stop a signature from meaning anything elsewhere."""
    lines = (DOMAIN, action.purpose, nonce, action.subject, action.digest, action.decision)
    return "\n".join(lines).encode()


def signature_is_valid(public_key: str, message: bytes, signature: str) -> bool:
    """Check ECDSA P-256 with SHA-256 over a base64url r||s signature.

    For any valid (r, s), (r, n - s) is also valid. Only the lower s is accepted,
    so nobody can turn one signature into a second one without the key.
    """
    data = decode_base64url(signature, length=SIGNATURE_BYTES)
    half = SIGNATURE_BYTES // 2
    r, s = int.from_bytes(data[:half]), int.from_bytes(data[half:])
    if s > _P256_ORDER // 2:
        return False
    try:
        decode_public_key(public_key).verify(
            encode_dss_signature(r, s), message, ec.ECDSA(SHA256())
        )
    except InvalidSignature:
        return False
    return True
