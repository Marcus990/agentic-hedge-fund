"""Finds the private https address at which Tailscale Serve offers the API."""

import shutil
import subprocess
from collections.abc import Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_pascal

from hedgefund.api.server import DEFAULT_PORT, LOOPBACK

_SECONDS = 5
_HTTPS_PORT = ":443"

type FindAddress = Callable[[], str | None]


class _Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_pascal)


class _Handler(_Model):
    proxy: str = ""


class _Site(_Model):
    handlers: Mapping[str, _Handler] = {}


class _ServeStatus(_Model):
    web: Mapping[str, _Site] = {}
    allow_funnel: Mapping[str, bool] = Field(default={})
    """Sites that Tailscale Funnel has opened to the whole internet."""


def find_private_address() -> str | None:
    """Ask Tailscale. Pairing by hand still works without an answer."""
    tailscale = shutil.which("tailscale")
    if tailscale is None:
        return None
    try:
        status = subprocess.run(  # noqa: S603
            [tailscale, "serve", "status", "--json"],
            capture_output=True,
            check=True,
            timeout=_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return read_private_address(status.stdout)


def read_private_address(status: bytes, *, port: int = DEFAULT_PORT) -> str | None:
    """The first site that passes everything to the API and is not public."""
    try:
        serve = _ServeStatus.model_validate_json(status)
    except ValidationError:
        return None
    targets = {f"http://{host}:{port}" for host in (LOOPBACK, "localhost")}
    for site, content in serve.web.items():
        root = content.handlers.get("/")
        if root is None or root.proxy.rstrip("/") not in targets or serve.allow_funnel.get(site):
            continue
        return f"https://{site.removesuffix(_HTTPS_PORT)}"
    return None
