"""Reasons the approval system says no, independent of HTTP."""

from enum import StrEnum


class Refusal(StrEnum):
    PAIRING_CODE_INVALID = "pairing_code_invalid"
    PAIRING_LOCKED = "pairing_locked"
    DEVICE_NOT_FOUND = "device_not_found"


class RefusedError(Exception):
    """A request was understood and refused. Carries no secrets, so it is safe to log."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal
