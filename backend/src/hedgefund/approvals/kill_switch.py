"""Stops all approvals. Easy to turn on, and deliberate to turn off."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from hedgefund.approvals.challenges import Challenge, SignedActions
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import Purpose, SignedAction, content_digest
from hedgefund.clock import Clock
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.connection import transaction


@dataclass(frozen=True)
class KillSwitchState:
    is_on: bool
    changed_at: datetime | None = None
    change_id: int = 0


class KillSwitch:
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        self._connection = connection
        self._clock = clock
        self._approvals = ApprovalRepository(connection)
        self._signed = SignedActions(connection)

    def state(self) -> KillSwitchState:
        change = self._approvals.latest_kill_switch_change()
        if change is None:
            return KillSwitchState(is_on=False)
        is_on = change.kind is ActivityKind.KILL_SWITCH_ON
        return KillSwitchState(is_on, change.occurred_at, change.id)

    def turn_on(self, device_id: UUID) -> None:
        """Needs no signature, because stopping must be quick. Repeating is harmless."""
        with transaction(self._connection):
            if not self.state().is_on:
                self._approvals.log(
                    ActivityKind.KILL_SWITCH_ON, self._clock.now(), device_id=device_id
                )

    def challenge(self, device_id: UUID) -> Challenge:
        with transaction(self._connection):
            return self._signed.issue(device_id, self._turn_off_action(), self._clock.now())

    def turn_off(self, device_id: UUID, nonce: str, signature: str) -> None:
        with transaction(self._connection):
            now = self._clock.now()
            self._signed.redeem(device_id, self._turn_off_action(), nonce, signature, now)
            self._approvals.log(ActivityKind.KILL_SWITCH_OFF, now, device_id=device_id)

    def _turn_off_action(self) -> SignedAction:
        """Names one use of the switch, so an old signature cannot undo a later one."""
        state = self.state()
        if not state.is_on:
            raise RefusedError(Refusal.KILL_SWITCH_ALREADY_OFF)
        content = {"change_id": state.change_id, "is_on": False}
        return SignedAction(
            Purpose.KILL_SWITCH_OFF, str(state.change_id), content_digest(content), "turn-off"
        )
