"""Pairing and paired devices."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel, ConfigDict, SecretStr, StringConstraints

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.approvals.encoding import decode_public_key
from hedgefund.domain.base import UtcDatetime

public = APIRouter(tags=["devices"])
protected = APIRouter(tags=["devices"])


def _check_public_key(text: str) -> str:
    decode_public_key(text)
    return text


class PairingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr
    device_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    public_key: Annotated[str, AfterValidator(_check_public_key)]


class PairingResponse(BaseModel):
    device_id: UUID
    token: str


class DeviceView(BaseModel):
    id: UUID
    name: str
    paired_at: UtcDatetime
    revoked_at: UtcDatetime | None
    is_current: bool


@public.post("/pairing", status_code=HTTPStatus.CREATED)
def pair_device(body: PairingRequest, needs: Needs) -> PairingResponse:
    paired = needs.pairing.pair(
        code=body.code.get_secret_value(), name=body.device_name, public_key=body.public_key
    )
    return PairingResponse(device_id=paired.device.id, token=paired.token)


@protected.get("/devices")
def list_devices(needs: Needs, current: CurrentDevice) -> list[DeviceView]:
    return [
        DeviceView(
            id=device.id,
            name=device.name,
            paired_at=device.paired_at,
            revoked_at=device.revoked_at,
            is_current=device.id == current.id,
        )
        for device in needs.pairing.devices()
    ]


@protected.delete("/devices/{device_id}", status_code=HTTPStatus.NO_CONTENT)
def revoke_device(device_id: UUID, needs: Needs) -> None:
    needs.pairing.revoke(device_id)
