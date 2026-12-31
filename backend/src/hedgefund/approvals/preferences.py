"""Changes preferences. Allowing more risk needs a signature, allowing less does not."""

import sqlite3
from decimal import Decimal
from typing import Self
from uuid import UUID

from hedgefund.approvals.challenges import Challenge, SignedActions
from hedgefund.approvals.loosening import changed_fields, loosened_fields
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import Purpose, SignedAction, content_digest, plain_decimal
from hedgefund.clock import Clock
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.connection import transaction
from hedgefund.db.preferences import PreferencesRepository
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol
from hedgefund.domain.portfolio import Preferences, RiskLimits


class PreferencesContent(DomainModel):
    """Preferences in the one written form that is shown and signed.

    Unknown fields are refused, so a preference added to the domain but not here
    fails loudly instead of being left out of what the owner signs.
    """

    horizon_years: int
    excluded_symbols: tuple[Symbol, ...]
    excluded_sectors: tuple[NonEmptyStr, ...]
    limits: RiskLimits

    @classmethod
    def of(cls, preferences: Preferences) -> Self:
        limits = {
            name: Decimal(plain_decimal(value)) if isinstance(value, Decimal) else value
            for name, value in preferences.limits.model_dump().items()
        }
        return cls.model_validate(
            {
                **preferences.model_dump(),
                "excluded_symbols": sorted(preferences.excluded_symbols),
                "excluded_sectors": sorted(preferences.excluded_sectors),
                "limits": limits,
            }
        )

    def to_preferences(self) -> Preferences:
        return Preferences.model_validate(self.model_dump())


class PreferencesService:
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        self._connection = connection
        self._clock = clock
        self._preferences = PreferencesRepository(connection)
        self._approvals = ApprovalRepository(connection)
        self._signed = SignedActions(connection)

    def current(self) -> Preferences:
        return self._preferences.current()

    def challenge(
        self, device_id: UUID, proposed: Preferences
    ) -> tuple[Challenge, tuple[str, ...]]:
        """Return a challenge and the names of the settings that would allow more risk."""
        with transaction(self._connection):
            challenge = self._signed.issue(device_id, _action(proposed), self._clock.now())
            return challenge, loosened_fields(self.current(), proposed)

    def change(
        self, device_id: UUID, proposed: Preferences, answer: tuple[str, str] | None
    ) -> None:
        """Save new preferences. `answer` is a nonce and signature, if there is one."""
        with transaction(self._connection):
            now, current = self._clock.now(), self.current()
            if answer is not None:
                self._signed.redeem(device_id, _action(proposed), *answer, now)
            elif loosened_fields(current, proposed):
                raise RefusedError(Refusal.SIGNATURE_REQUIRED)
            changed = changed_fields(current, proposed)
            if changed:
                nonce = None if answer is None else answer[0]
                self._preferences.add(proposed, changed_at=now, device_id=device_id, nonce=nonce)
                self._approvals.log(
                    ActivityKind.PREFERENCES_CHANGED, now, device_id=device_id, details=changed
                )


def _action(proposed: Preferences) -> SignedAction:
    content = PreferencesContent.of(proposed).model_dump(mode="json")
    return SignedAction(Purpose.PREFERENCES_CHANGE, "preferences", content_digest(content), "apply")
