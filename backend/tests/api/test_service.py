from pathlib import Path

import pytest
import uvicorn
from api_support import PRACTICE, FakeClock, Phone
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hedgefund.config import Settings
from hedgefund.pipeline.cli import Actions, main


def test_serve_connects_a_paired_phone_to_the_account(
    tmp_path: Path, clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db")
    main(["deposit", "10000"], settings, clock)
    main(["pair"], settings, clock)
    code = capsys.readouterr().out.split("Pairing code: ")[1].split()[0]
    configs: list[uvicorn.Config] = []
    assert main(["serve"], settings, clock, Actions(serve=configs.append)) == 0
    (config,) = configs
    assert config.host == "127.0.0.1"
    assert isinstance(config.app, FastAPI)
    api = TestClient(config.app)
    body = {"code": code, "device_name": "Phone", "public_key": Phone().public_key}
    token = api.post("/v1/pairing", json=body).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    api.params = PRACTICE  # type: ignore[assignment]
    assert api.get("/v1/portfolio", headers=headers).json()["total_value"] == "10000"
    for screen in ("today", "team", "activity", "trade-counts"):
        assert api.get(f"/v1/{screen}", headers=headers).status_code == 200
