"""Append one change at a time so editing one desk never overwrites another."""

import sqlite3
from uuid import UUID

from hedgefund.domain.base import UtcDatetime
from hedgefund.domain.research import AgentRole


class AgentModels:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def current(self) -> dict[str, str]:
        rows = self._connection.execute(
            """SELECT scope, model FROM agent_models
               WHERE version IN (SELECT MAX(version) FROM agent_models GROUP BY scope)
               AND model IS NOT NULL"""
        )
        return dict(rows.fetchall())

    def change(
        self, role: AgentRole | None, model: str | None, now: UtcDatetime, device: UUID
    ) -> None:
        self._connection.execute(
            "INSERT INTO agent_models(scope,model,changed_at,device_id) VALUES (?,?,?,?)",
            (role or "", model, now.isoformat(), str(device)),
        )
