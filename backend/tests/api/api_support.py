"""A phone, a clock and an API over a real database file, for tests."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hedgefund.api.dependencies import Dependencies
from hedgefund.approvals.encoding import encode_base64url
from hedgefund.db.connection import connect

P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


@dataclass
class FakeClock:
    current: datetime

    def now(self) -> datetime:
        return self.current

    def advance(self, **parts: float) -> None:
        self.current += timedelta(**parts)


@dataclass
class Phone:
    """A device key like the one behind Face ID."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )

    @property
    def public_key(self) -> str:
        point = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return encode_base64url(point)

    def sign(self, challenge: dict[str, Any], *, high_s: bool = False, **changes: str) -> str:
        """Follow docs/API.md from the challenge alone, as the app does.

        `changes` makes the phone sign something other than what it was asked to.
        """
        parts = challenge | changes
        names = ("purpose", "nonce", "subject", "digest", "decision")
        lines = ["agentic-hedge-fund/signed-action/v1", *(parts[name] for name in names)]
        der = self.key.sign("\n".join(lines).encode(), ec.ECDSA(SHA256()))
        r, s = decode_dss_signature(der)
        if (s > P256_ORDER // 2) != high_s:
            s = P256_ORDER - s
        return encode_base64url(r.to_bytes(32) + s.to_bytes(32))

    def answer(self, challenge: dict[str, Any], **changes: str) -> dict[str, str]:
        return {"nonce": challenge["nonce"], "signature": self.sign(challenge, **changes)}


@dataclass
class Backend:
    """Opens a fresh connection per request, as the real composition must."""

    path: Path
    clock: FakeClock

    @contextmanager
    def __call__(self) -> Iterator[Dependencies]:
        with closing(connect(self.path)) as connection:
            yield Dependencies(connection=connection, clock=self.clock)
