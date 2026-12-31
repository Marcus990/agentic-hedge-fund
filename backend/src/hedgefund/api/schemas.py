"""Building blocks shared by request and response bodies."""

from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict

from hedgefund.approvals.challenges import NONCE_BYTES, Challenge
from hedgefund.approvals.encoding import decode_base64url
from hedgefund.approvals.signing import SIGNATURE_BYTES
from hedgefund.domain.base import UtcDatetime


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResponseBody(BaseModel):
    """Marks fields with defaults as always present, which gives the app better types."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


def _base64url(length: int) -> AfterValidator:
    def check(text: str) -> str:
        decode_base64url(text, length=length)
        return text

    return AfterValidator(check)


class SignedAnswer(RequestBody):
    """A challenge's nonce and the signature over its message."""

    nonce: Annotated[str, _base64url(NONCE_BYTES)]
    signature: Annotated[str, _base64url(SIGNATURE_BYTES)]


class ChallengeView(ResponseBody):
    """The parts of the message to sign, except its fixed first line."""

    purpose: str
    nonce: str
    subject: str
    digest: str
    decision: str
    expires_at: UtcDatetime

    @classmethod
    def of(cls, challenge: Challenge, **content: object) -> Self:
        action = challenge.action
        return cls.model_validate(
            {
                "purpose": action.purpose.value,
                "nonce": challenge.nonce,
                "subject": action.subject,
                "digest": action.digest,
                "decision": action.decision,
                "expires_at": challenge.expires_at,
                **content,
            }
        )
