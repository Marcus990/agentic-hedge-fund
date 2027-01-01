"""Storage for the questions that agents are working on."""

import json
import sqlite3
from uuid import UUID

from hedgefund.domain.activity import AgentTask
from hedgefund.domain.base import UtcDatetime


class AgentTaskRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def start(self, task: AgentTask) -> None:
        self._connection.execute(
            "INSERT INTO agent_tasks (id, run_id, agent, symbol, sources, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(task.id),
                str(task.run_id),
                task.agent.value,
                task.symbol,
                json.dumps(task.sources),
                task.started_at.isoformat(),
            ),
        )

    def finish(self, task_id: UUID, finished_at: UtcDatetime) -> None:
        self._connection.execute(
            "UPDATE agent_tasks SET finished_at = ? WHERE id = ?",
            (finished_at.isoformat(), str(task_id)),
        )

    def in_run(self, run_id: UUID) -> tuple[AgentTask, ...]:
        """Oldest first."""
        rows = self._connection.execute(
            "SELECT * FROM agent_tasks WHERE run_id = ? ORDER BY rowid", (str(run_id),)
        )
        return tuple(
            AgentTask.model_validate({**dict(row), "sources": json.loads(row["sources"])})
            for row in rows
        )
