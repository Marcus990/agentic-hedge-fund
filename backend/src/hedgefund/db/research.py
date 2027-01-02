"""Storage for research runs, accepted records and rejected attempts."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime
from uuid import UUID

from hedgefund.db.agent_tasks import AgentTaskRepository
from hedgefund.db.checkups import CheckupRepository
from hedgefund.domain.checkups import Checkup
from hedgefund.domain.records import PitchResearch, RejectedAttempt, ResearchRun, RunPurpose
from hedgefund.domain.research import AgentRole, Pitch, Scorecard, SkepticMemo


class ResearchRepository:
    """Records are added once and never changed.

    Callers must verify a record before adding it.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self.tasks = AgentTaskRepository(connection)
        self.checkups = CheckupRepository(connection)

    def add_run(self, run: ResearchRun) -> None:
        self._connection.execute(
            "INSERT INTO research_runs (id, started_at, cutoff, purpose) VALUES (?, ?, ?, ?)",
            (str(run.id), run.started_at.isoformat(), run.cutoff.isoformat(), run.purpose.value),
        )

    def get_run(self, run_id: UUID) -> ResearchRun | None:
        row = self._connection.execute(
            "SELECT id, started_at, cutoff, purpose FROM research_runs WHERE id = ?", (str(run_id),)
        ).fetchone()
        return None if row is None else ResearchRun.model_validate(dict(row))

    def latest_run(self, purpose: RunPurpose = RunPurpose.IDEAS) -> ResearchRun | None:
        row = self._connection.execute(
            "SELECT id, started_at, cutoff, purpose FROM research_runs WHERE purpose = ? "
            "ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (purpose.value,),
        ).fetchone()
        return None if row is None else ResearchRun.model_validate(dict(row))

    def symbols_in(self, run_id: UUID) -> tuple[str, ...]:
        """Every stock that an agent answered about, or failed to, in alphabetical order."""
        rows = self._connection.execute(
            "SELECT DISTINCT symbol FROM research_records WHERE run_id = ?", (str(run_id),)
        )
        answered = {row["symbol"] for row in rows}
        blocked = {attempt.symbol for attempt in self.rejections(run_id)}
        return tuple(sorted(answered | {symbol for symbol in blocked if symbol is not None}))

    def latest_checkup(self, symbol: str) -> Checkup | None:
        return self.checkups.latest(symbol)

    def add_scorecard(self, run_id: UUID, scorecard: Scorecard) -> None:
        self._add(run_id, "scorecard", scorecard.agent, scorecard)

    def add_memo(self, run_id: UUID, memo: SkepticMemo) -> None:
        self._add(run_id, "memo", AgentRole.SKEPTIC, memo)

    def add_pitch(self, run_id: UUID, pitch: Pitch) -> None:
        self._add(run_id, "pitch", AgentRole.PORTFOLIO_MANAGER, pitch)

    def add_rejection(self, attempt: RejectedAttempt) -> None:
        self._connection.execute(
            "INSERT INTO rejected_attempts (id, run_id, created_at, body) VALUES (?, ?, ?, ?)",
            (
                str(attempt.id),
                str(attempt.run_id),
                attempt.created_at.isoformat(),
                attempt.model_dump_json(),
            ),
        )

    def scorecards(self, run_id: UUID, symbol: str) -> tuple[Scorecard, ...]:
        """Every accepted scorecard for a stock in one run, ordered by agent."""
        return tuple(
            Scorecard.model_validate_json(body)
            for body in self._bodies(run_id, "scorecard", symbol)
        )

    def count_accepted(self, run_id: UUID) -> dict[AgentRole, int]:
        """How many answers of each agent passed the checks."""
        rows = self._connection.execute(
            "SELECT agent, COUNT(*) AS answers FROM research_records WHERE run_id = ? "
            "GROUP BY agent",
            (str(run_id),),
        )
        return {AgentRole(row["agent"]): row["answers"] for row in rows}

    def all_scorecards(self) -> tuple[Scorecard, ...]:
        """Every accepted scorecard, oldest first."""
        rows = self._connection.execute(
            "SELECT body FROM research_records WHERE kind = 'scorecard' ORDER BY created_at, rowid"
        )
        return tuple(Scorecard.model_validate_json(row["body"]) for row in rows)

    def symbols_studied_since(self, moment: datetime) -> frozenset[str]:
        """Stocks whose research was finished since `moment`."""
        rows = self._connection.execute("SELECT symbol, finished_at FROM studies")
        return frozenset(
            row["symbol"] for row in rows if datetime.fromisoformat(row["finished_at"]) >= moment
        )

    def finish_studies(self, run_id: UUID, symbols: Iterable[str], finished_at: datetime) -> None:
        self._connection.executemany(
            "INSERT INTO studies (run_id, symbol, finished_at) VALUES (?, ?, ?)",
            [(str(run_id), symbol, finished_at.isoformat()) for symbol in symbols],
        )

    def latest_studies(self, limit: int) -> tuple[tuple[ResearchRun, str], ...]:
        """The companies studied most recently, newest first, once each."""
        rows = self._connection.execute(
            "SELECT run_id, symbol FROM studies ORDER BY finished_at DESC, symbol"
        )
        newest: dict[str, str] = {}
        for row in rows:
            newest.setdefault(row["symbol"], row["run_id"])
        found = ((self.get_run(UUID(run_id)), symbol) for symbol, run_id in newest.items())
        return tuple((run, symbol) for run, symbol in found if run is not None)[:limit]

    def memo(self, run_id: UUID, symbol: str) -> SkepticMemo | None:
        bodies = self._bodies(run_id, "memo", symbol)
        return SkepticMemo.model_validate_json(bodies[0]) if bodies else None

    def set_block(self, account_id: UUID, pitch_id: UUID, reasons: Sequence[str]) -> None:
        """Remember why a pitch got no order in an account, replacing any earlier answer."""
        self._connection.execute(
            "INSERT INTO pitch_blocks (account_id, pitch_id, reasons) VALUES (?, ?, ?) "
            "ON CONFLICT (account_id, pitch_id) DO UPDATE SET reasons = excluded.reasons",
            (str(account_id), str(pitch_id), json.dumps(list(reasons))),
        )

    def block_reasons(self, account_id: UUID, pitch_id: UUID) -> tuple[str, ...]:
        """Why a pitch got no order. Empty if it got one, or was never sized."""
        row = self._connection.execute(
            "SELECT reasons FROM pitch_blocks WHERE account_id = ? AND pitch_id = ?",
            (str(account_id), str(pitch_id)),
        ).fetchone()
        return () if row is None else tuple(json.loads(row["reasons"]))

    def rejections(self, run_id: UUID) -> tuple[RejectedAttempt, ...]:
        """Work that stayed blocked, without first tries that the agent was asked to correct."""
        return tuple(item for item in self._attempts(run_id) if not item.retried)

    def first_tries(self, run_id: UUID) -> tuple[RejectedAttempt, ...]:
        """Blocked answers that the agent was then asked to correct."""
        return tuple(item for item in self._attempts(run_id) if item.retried)

    def _attempts(self, run_id: UUID) -> tuple[RejectedAttempt, ...]:
        rows = self._connection.execute(
            "SELECT body FROM rejected_attempts WHERE run_id = ? ORDER BY created_at, rowid",
            (str(run_id),),
        )
        return tuple(RejectedAttempt.model_validate_json(row["body"]) for row in rows)

    def get_pitch(self, pitch_id: UUID) -> Pitch | None:
        row = self._pitch_row(pitch_id)
        return None if row is None else Pitch.model_validate_json(row["body"])

    def pitches(self) -> tuple[Pitch, ...]:
        """Every pitch, oldest first."""
        rows = self._connection.execute(
            "SELECT body FROM research_records WHERE kind = 'pitch' ORDER BY created_at, rowid"
        )
        return tuple(Pitch.model_validate_json(row["body"]) for row in rows)

    def latest_pitches(self, limit: int) -> tuple[Pitch, ...]:
        """The most recent pitches, newest first."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        rows = self._connection.execute(
            "SELECT body FROM research_records WHERE kind = 'pitch' "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        )
        return tuple(Pitch.model_validate_json(row["body"]) for row in rows)

    def research_for_pitch(self, pitch_id: UUID) -> PitchResearch | None:
        """The pitch with the scorecards and memo from the same run and stock."""
        row = self._pitch_row(pitch_id)
        if row is None:
            return None
        run_id, symbol = UUID(row["run_id"]), row["symbol"]
        return PitchResearch(
            pitch=Pitch.model_validate_json(row["body"]),
            scorecards=self.scorecards(run_id, symbol),
            skeptic_memo=self.memo(run_id, symbol),
        )

    def _add(
        self, run_id: UUID, kind: str, agent: AgentRole, record: Scorecard | SkepticMemo | Pitch
    ) -> None:
        self._connection.execute(
            "INSERT INTO research_records (id, run_id, kind, agent, symbol, created_at, body) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                str(record.id),
                str(run_id),
                kind,
                agent.value,
                record.symbol,
                record.created_at.isoformat(),
                record.model_dump_json(),
            ),
        )

    def _bodies(self, run_id: UUID, kind: str, symbol: str) -> list[str]:
        rows = self._connection.execute(
            "SELECT body FROM research_records WHERE run_id = ? AND kind = ? AND symbol = ? "
            "ORDER BY agent",
            (str(run_id), kind, symbol),
        )
        return [row["body"] for row in rows]

    def _pitch_row(self, pitch_id: UUID) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self._connection.execute(
            "SELECT run_id, symbol, body FROM research_records WHERE id = ? AND kind = 'pitch'",
            (str(pitch_id),),
        ).fetchone()
        return row
