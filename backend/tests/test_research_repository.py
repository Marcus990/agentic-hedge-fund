import sqlite3
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from agent_factories import make_memo, make_pitch, make_scorecard
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.records import (
    PitchResearch,
    RejectedAttempt,
    RejectionReason,
    ResearchRun,
)
from hedgefund.domain.research import AgentRole


@pytest.fixture
def repository(database: sqlite3.Connection) -> ResearchRepository:
    return ResearchRepository(database)


def start_run(repository: ResearchRepository, now: datetime) -> ResearchRun:
    run = ResearchRun(started_at=now, cutoff=now)
    repository.add_run(run)
    return run


def test_run_cutoff_cannot_follow_its_start(now: datetime) -> None:
    with pytest.raises(ValidationError, match="cutoff"):
        ResearchRun(started_at=now, cutoff=now + timedelta(seconds=1))


def test_records_round_trip_exactly(repository: ResearchRepository, now: datetime) -> None:
    run = start_run(repository, now)
    card, memo, pitch = make_scorecard(now), make_memo(now), make_pitch(now)
    repository.add_scorecard(run.id, card)
    repository.add_memo(run.id, memo)
    repository.add_pitch(run.id, pitch)
    assert repository.get_run(run.id) == run
    assert repository.scorecards(run.id, "ACME") == (card,)
    assert repository.memo(run.id, "ACME") == memo
    assert repository.get_pitch(pitch.id) == pitch


def test_missing_records_are_none(repository: ResearchRepository, now: datetime) -> None:
    run = start_run(repository, now)
    assert repository.get_run(uuid4()) is None
    assert repository.get_pitch(uuid4()) is None
    assert repository.research_for_pitch(uuid4()) is None
    assert repository.memo(run.id, "ACME") is None


def test_a_scorecard_id_is_not_a_pitch(repository: ResearchRepository, now: datetime) -> None:
    run = start_run(repository, now)
    card = make_scorecard(now)
    repository.add_scorecard(run.id, card)
    assert repository.get_pitch(card.id) is None


def test_research_for_pitch_uses_only_its_run_and_stock(
    repository: ResearchRepository, now: datetime
) -> None:
    earlier, run = start_run(repository, now), start_run(repository, now)
    repository.add_scorecard(earlier.id, make_scorecard(now))
    repository.add_scorecard(run.id, make_scorecard(now, symbol="OTHER"))
    filings = make_scorecard(now, agent=AgentRole.FILINGS)
    fundamentals = make_scorecard(now)
    memo, pitch = make_memo(now), make_pitch(now)
    repository.add_scorecard(run.id, fundamentals)
    repository.add_scorecard(run.id, filings)
    repository.add_memo(run.id, memo)
    repository.add_pitch(run.id, pitch)
    assert repository.research_for_pitch(pitch.id) == PitchResearch(
        pitch=pitch, scorecards=(filings, fundamentals), skeptic_memo=memo
    )


def test_latest_pitches_are_newest_first_and_limited(
    repository: ResearchRepository, now: datetime
) -> None:
    pitches = [make_pitch(now + timedelta(days=day)) for day in (1, 0, 2)]
    for pitch in pitches:
        repository.add_pitch(start_run(repository, now).id, pitch)
    assert repository.latest_pitches(2) == (pitches[2], pitches[0])
    with pytest.raises(ValueError, match="at least 1"):
        repository.latest_pitches(0)


def test_an_agent_reports_once_per_stock_and_run(
    repository: ResearchRepository, now: datetime
) -> None:
    run = start_run(repository, now)
    repository.add_scorecard(run.id, make_scorecard(now))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        repository.add_scorecard(run.id, make_scorecard(now))


def test_records_need_a_run_and_an_analyst(repository: ResearchRepository, now: datetime) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        repository.add_scorecard(uuid4(), make_scorecard(now))
    run = start_run(repository, now)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        repository.add_scorecard(run.id, make_scorecard(now, agent=AgentRole.SKEPTIC))


@pytest.mark.parametrize("table", ["research_runs", "research_records", "rejected_attempts"])
def test_history_cannot_be_rewritten(
    repository: ResearchRepository, database: sqlite3.Connection, now: datetime, table: str
) -> None:
    run = start_run(repository, now)
    repository.add_scorecard(run.id, make_scorecard(now))
    repository.add_rejection(make_rejection(run, now))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        database.execute(f"UPDATE {table} SET id = 'x'")  # noqa: S608


def make_rejection(run: ResearchRun, now: datetime) -> RejectedAttempt:
    return RejectedAttempt(
        run_id=run.id,
        agent=AgentRole.CATALYST,
        symbol="ACME",
        created_at=now,
        reason=RejectionReason.FAILED_CHECKS,
        problems=("fact 'x' does not exist",),
        output="{}",
    )


def test_rejections_are_kept_per_run(repository: ResearchRepository, now: datetime) -> None:
    run, other = start_run(repository, now), start_run(repository, now)
    rejection = make_rejection(run, now)
    repository.add_rejection(rejection)
    assert repository.rejections(run.id) == (rejection,)
    assert repository.rejections(other.id) == ()
