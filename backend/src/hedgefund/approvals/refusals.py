"""Reasons the approval system says no, independent of HTTP."""

from enum import StrEnum


class Refusal(StrEnum):
    PAIRING_CODE_INVALID = "pairing_code_invalid"
    PAIRING_LOCKED = "pairing_locked"
    DEVICE_NOT_FOUND = "device_not_found"
    DEVICE_REVOKED = "device_revoked"
    CHALLENGE_NOT_FOUND = "challenge_not_found"
    CHALLENGE_USED = "challenge_used"
    CHALLENGE_EXPIRED = "challenge_expired"
    CHALLENGE_MISMATCH = "challenge_mismatch"
    SIGNATURE_REQUIRED = "signature_required"
    SIGNATURE_INVALID = "signature_invalid"
    TICKET_NOT_FOUND = "ticket_not_found"
    TICKET_ALREADY_DECIDED = "ticket_already_decided"
    TICKET_EXPIRED = "ticket_expired"
    POSITION_NOT_FOUND = "position_not_found"
    NOT_ENOUGH_SHARES = "not_enough_shares"
    PRICE_UNAVAILABLE = "price_unavailable"
    SALE_IN_PROGRESS = "sale_in_progress"
    ORDER_ABOVE_LIMIT = "order_above_limit"
    SALE_NOT_ALLOWED = "sale_not_allowed"
    POSITION_STILL_TRADES = "position_still_trades"
    ACCOUNT_NOT_FOUND = "account_not_found"
    ACCOUNT_NAME_TAKEN = "account_name_taken"
    BROKER_ACCOUNT_NOT_FOUND = "broker_account_not_found"
    BROKER_ACCOUNT_TAKEN = "broker_account_taken"
    ACCOUNT_IS_PAPER = "account_is_paper"
    ACCOUNT_IS_READ_ONLY = "account_is_read_only"
    TOO_MANY_ACCOUNTS = "too_many_accounts"
    KILL_SWITCH_ON = "kill_switch_on"
    KILL_SWITCH_ALREADY_OFF = "kill_switch_already_off"


class RefusedError(Exception):
    """A request was understood and refused. Carries no secrets, so it is safe to log."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal
