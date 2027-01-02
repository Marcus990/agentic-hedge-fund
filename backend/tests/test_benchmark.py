import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from agent_desk import FixedClock
from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.model import BudgetExceededError, ModelTimeoutError, RefusedError
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.domain.records import RejectionReason
from hedgefund.domain.spending import ModelCall, TokenUsage
from hedgefund.pipeline.benchmark import Benchmark, Case, ModelScore, describe, saved_cases
from hedgefund.pipeline.cli import main
from hedgefund.pipeline.models import ModelShelf
from pipeline_support import ANALYST_REPLIES, DailyHarness, evidence, memo


@pytest.fixture
def studied(database: sqlite3.Connection, now: datetime) -> DailyHarness:
    harness = DailyHarness(database, now)
    harness.deposit()
    harness.run()
    return harness


@pytest.fixture
def cases(studied: DailyHarness) -> tuple[Case, ...]:
    return saved_cases(studied.database, 3)


def compare(studied: DailyHarness, cases: tuple[Case, ...], *replies: object) -> ModelScore:
    ticks = iter((0.0, 8.0))
    benchmark = Benchmark(studied.database, FixedClock(studied.now), monotonic=lambda: next(ticks))
    [score] = benchmark.compare({"one": FakeLanguageModel(replies)}, cases)  # type: ignore[arg-type]
    return score


def test_a_case_holds_the_facts_that_the_team_saw(
    studied: DailyHarness, cases: tuple[Case, ...]
) -> None:
    [case] = cases
    seen = {fact["id"] for request in studied.analysts.requests for fact in request.data["facts"]}  # type: ignore[attr-defined]
    assert case.symbol == "ACME"
    assert seen <= {fact.id for fact in case.facts}
    assert all(fact.retrieved_at <= case.run.cutoff for fact in case.facts)


def test_a_reliable_model_passes_and_changes_nothing(
    studied: DailyHarness, cases: tuple[Case, ...]
) -> None:
    before = list(studied.database.iterdump())
    score = compare(studied, cases, *ANALYST_REPLIES, memo)
    assert (score.accepted, score.answers, score.seconds) == (3, 3, 8.0)
    assert list(studied.database.iterdump()) == before
    assert "3 of 3 answers passed" in describe([score])


def test_each_kind_of_failure_is_counted(studied: DailyHarness, cases: tuple[Case, ...]) -> None:
    invented = {
        "score": 4,
        "confidence": "0.6",
        "summary": "A steady business",
        "evidence": [evidence("fundamentals", "made-up-fact")],
        "warnings": [],
        "unknowns": [],
    }
    score = compare(studied, cases, invented, invented, {"score": 9})
    assert score.accepted == 0
    assert score.rejected == {
        RejectionReason.FAILED_CHECKS: 1,
        RejectionReason.INVALID_OUTPUT: 1,
    }
    report = describe([score])
    assert "1 made a claim that failed the checks" in report
    assert "fundamentals on ACME" in report


def test_only_this_models_new_calls_are_its_cost(
    studied: DailyHarness, cases: tuple[Case, ...]
) -> None:
    calls = ModelCallRepository(studied.database)

    def spend(model: str, dollars: int) -> None:
        call = ModelCall(
            model=model,
            purpose="test",
            created_at=studied.now,
            usage=TokenUsage(),
            cost_usd=Decimal(dollars),
        )
        assert calls.add_within(call, ()) is None

    def costly(_: object) -> dict[str, object]:
        spend("one", 2)
        spend("other", 4)
        raise ModelTimeoutError("slow")

    spend("one", 1)
    assert compare(studied, cases, costly, *[ModelTimeoutError("slow")] * 2).cost_usd == 2


def test_a_refusal_is_counted_as_one(studied: DailyHarness, cases: tuple[Case, ...]) -> None:
    score = compare(studied, cases, *[RefusedError(None)] * 2)
    assert score.rejected == {RejectionReason.REFUSED: 2}


def test_a_model_that_stops_early_does_not_stop_the_others(
    studied: DailyHarness, cases: tuple[Case, ...]
) -> None:
    def over_budget(_: object) -> dict[str, object]:
        raise BudgetExceededError("the daily budget is used up")

    models = {
        "stopped": FakeLanguageModel([over_budget]),
        "fine": FakeLanguageModel((*ANALYST_REPLIES, memo)),
    }
    stopped, fine = Benchmark(studied.database, FixedClock(studied.now)).compare(models, cases)
    assert stopped.stopped == "the daily budget is used up"
    assert "do not compare it" in describe([stopped])
    assert (fine.accepted, fine.stopped) == (3, None)


def test_long_problem_lists_are_shortened() -> None:
    score = ModelScore("one", accepted=1, problems=[f"problem {n}" for n in range(7)])
    assert "and 2 more problems" in describe([score])


def test_a_company_is_used_once_from_its_newest_study(studied: DailyHarness) -> None:
    studied.analysts = FakeLanguageModel(ANALYST_REPLIES)
    studied.deciders = FakeLanguageModel((memo, {"ideas": []}))
    studied.run(after=timedelta(days=22))
    [case] = saved_cases(studied.database, 5)
    assert case.run.started_at == studied.now + timedelta(days=22)
    assert saved_cases(studied.database, 0) == ()


def test_the_command_needs_research_and_known_models(
    tmp_path: Path, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db")
    assert main(["benchmark", "claude-opus-5-6"], settings, FixedClock(now)) == 1
    assert "Finish one daily run first" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["benchmark", "x", "--companies", "0"], settings, FixedClock(now))


def test_the_command_reports_every_model(
    tmp_path: Path,
    now: datetime,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The provider never answers in time, so every question goes unanswered."""
    models = tmp_path / "models.toml"
    models.write_text(
        '[models.local]\nbase_url = "http://localhost/v1"\nmodel = "m"\n'
        "input_usd = 0\noutput_usd = 0\n"
    )
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db", models_file=models)
    with closing(connect(settings.database_path)) as connection:
        migrate(connection)
        harness = DailyHarness(connection, now)
        harness.deposit()
        harness.run()
    down = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(504)))
    monkeypatch.setattr(ModelShelf, "_http", down)
    assert main(["benchmark", "unknown"], settings, FixedClock(now)) == 1
    assert "unknown model" in capsys.readouterr().err
    assert main(["benchmark", "local"], settings, FixedClock(now)) == 0
    assert "0 of 2 answers passed" in capsys.readouterr().out
