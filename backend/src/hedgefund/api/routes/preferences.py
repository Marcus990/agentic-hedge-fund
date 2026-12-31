"""Preferences and risk limits."""

from http import HTTPStatus
from typing import Self

from fastapi import APIRouter
from pydantic import model_validator

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import ChallengeView, RequestBody, SignedAnswer
from hedgefund.approvals.preferences import PreferencesContent

router = APIRouter(prefix="/preferences", tags=["preferences"])


class PreferencesProposal(RequestBody):
    preferences: PreferencesContent

    @model_validator(mode="after")
    def _is_complete(self) -> Self:
        """A forgotten limit would otherwise return to its default without a word."""
        limits = self.preferences.limits
        missing = sorted(set(type(limits).model_fields) - limits.model_fields_set)
        if missing:
            raise ValueError(f"limits must include {', '.join(missing)}")
        self.preferences.to_preferences()
        return self


class PreferencesChange(PreferencesProposal):
    answer: SignedAnswer | None = None


class PreferencesChallengeView(ChallengeView):
    preferences: PreferencesContent
    loosens: tuple[str, ...]


@router.get("")
def get_preferences(needs: Needs) -> PreferencesContent:
    return PreferencesContent.of(needs.preferences.current())


@router.post("/challenge", status_code=HTTPStatus.CREATED)
def request_change(
    body: PreferencesProposal, needs: Needs, device: CurrentDevice
) -> PreferencesChallengeView:
    proposed = body.preferences.to_preferences()
    challenge, loosens = needs.preferences.challenge(device.id, proposed)
    return PreferencesChallengeView.of(
        challenge, preferences=PreferencesContent.of(proposed), loosens=loosens
    )


@router.put("")
def change_preferences(
    body: PreferencesChange, needs: Needs, device: CurrentDevice
) -> PreferencesContent:
    """Replace every preference. Leave out `answer` if nothing gets looser."""
    answer = None if body.answer is None else (body.answer.nonce, body.answer.signature)
    needs.preferences.change(device.id, body.preferences.to_preferences(), answer)
    return PreferencesContent.of(needs.preferences.current())
