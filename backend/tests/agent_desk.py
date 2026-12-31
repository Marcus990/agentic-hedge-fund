"""Runs agents against a real database with scripted model answers."""

import sqlite3
from datetime import datetime

from hedgefund.agents.fake import FakeLanguageModel, Reply
from hedgefund.agents.session import AgentSession
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.records import ResearchRun


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class Desk:
    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.research = ResearchRepository(database)
        self.run = ResearchRun(started_at=now, cutoff=now)
        self.research.add_run(self.run)
        self.model = FakeLanguageModel()
        self._clock = FixedClock(now)

    def session(self, *replies: Reply) -> AgentSession:
        """Start a session whose model gives these replies in order."""
        self.model = FakeLanguageModel(replies)
        return AgentSession(self.model, self.research, self._clock)
