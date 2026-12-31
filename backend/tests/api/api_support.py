"""A phone, a clock and an API over a real database file, for tests."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hedgefund.api.dependencies import Dependencies
from hedgefund.approvals.encoding import encode_base64url
from hedgefund.db.connection import connect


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


@dataclass
class Backend:
    """Opens a fresh connection per request, as the real composition must."""

    path: Path
    clock: FakeClock

    @contextmanager
    def __call__(self) -> Iterator[Dependencies]:
        with closing(connect(self.path)) as connection:
            yield Dependencies(connection=connection, clock=self.clock)
