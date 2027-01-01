"""Allows real orders in one account. Quick to turn off, and deliberate to turn on.

This alone sends nothing. Each order still needs its own signature.
"""

import sqlite3
from uuid import UUID

from hedgefund.approvals.challenges import Challenge, SignedActions
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import Purpose, SignedAction, content_digest
from hedgefund.clock import Clock
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.connection import transaction
from hedgefund.db.live_trading import LiveTradingChange, LiveTradingRepository
from hedgefund.domain.accounts import Account, AccountMode, LiveLimits
from hedgefund.domain.base import DomainModel


class LiveTradingProposal(DomainModel):
    """What the owner signs to turn real orders on, or to change the limits."""

    account_id: UUID
    after_change: int
    """The latest change so far, so an old signature cannot undo a later one."""
    limits: LiveLimits


class LiveTrading:
    def __init__(self, connection: sqlite3.Connection, clock: Clock, account: Account) -> None:
        if account.mode is not AccountMode.LIVE:
            raise RefusedError(Refusal.ACCOUNT_IS_PAPER)
        self._connection = connection
        self._clock = clock
        self._account = account
        self._changes = LiveTradingRepository(connection)
        self._approvals = ApprovalRepository(connection)
        self._signed = SignedActions(connection)

    def latest(self) -> LiveTradingChange | None:
        return self._changes.latest(self._account.id)

    def challenge(
        self, device_id: UUID, limits: LiveLimits
    ) -> tuple[LiveTradingProposal, Challenge]:
        with transaction(self._connection):
            proposal = self._proposal(limits)
            return proposal, self._signed.issue(device_id, _action(proposal), self._clock.now())

    def turn_on(self, device_id: UUID, limits: LiveLimits, *, nonce: str, signature: str) -> None:
        """Also changes the limits. Even lower ones need a signature, to keep one rule."""
        with transaction(self._connection):
            now = self._clock.now()
            self._signed.redeem(device_id, _action(self._proposal(limits)), nonce, signature, now)
            self._changes.add(
                self._account.id, limits, changed_at=now, device_id=device_id, nonce=nonce
            )
            self._approvals.log(
                ActivityKind.LIVE_TRADING_ON,
                now,
                device_id=device_id,
                details=(
                    self._account.name,
                    f"Up to US${limits.largest_order:,.2f} an order",
                    f"Up to US${limits.largest_day:,.2f} a day",
                ),
            )

    def turn_off(self, device_id: UUID) -> None:
        """Needs no signature, because stopping must be quick. Repeating is harmless."""
        with transaction(self._connection):
            latest = self.latest()
            if latest is None or latest.limits is None:
                return
            now = self._clock.now()
            self._changes.add(
                self._account.id, None, changed_at=now, device_id=device_id, nonce=None
            )
            self._approvals.log(
                ActivityKind.LIVE_TRADING_OFF,
                now,
                device_id=device_id,
                details=(self._account.name,),
            )

    def _proposal(self, limits: LiveLimits) -> LiveTradingProposal:
        latest = self.latest()
        return LiveTradingProposal(
            account_id=self._account.id,
            after_change=0 if latest is None else latest.id,
            limits=limits,
        )


def _action(proposal: LiveTradingProposal) -> SignedAction:
    content = proposal.model_dump(mode="json")
    return SignedAction(
        Purpose.LIVE_TRADING_ON, str(proposal.account_id), content_digest(content), "turn-on"
    )
