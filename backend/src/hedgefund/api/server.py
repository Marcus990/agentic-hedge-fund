"""How the API listens."""

import uvicorn
from fastapi import FastAPI

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 8787


def server_config(
    app: FastAPI, *, host: str = LOOPBACK, port: int = DEFAULT_PORT
) -> uvicorn.Config:
    """Listen on this Mac only. A private proxy such as Tailscale Serve adds HTTPS."""
    return uvicorn.Config(app, host=host, port=port, server_header=False)
