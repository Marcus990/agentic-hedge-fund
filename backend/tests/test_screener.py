from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hedgefund.db.prices import PriceSummary
from hedgefund.screener.models import (
    Component,
    Exclusion,
    Flag,
    Fundamentals,
    Lead,
    ScreenConfig,
    ScreenResult,
)
from hedgefund.screener.screen import UnusableMarketDataError, percentile, screen
from screener_builders import KNOWN_BY, PRICE_DAY, make_fundamentals, make_summary


def run(
    summaries: Sequence[PriceSummary],
    fundamentals: Sequence[Fundamentals] | None = None,
    leads: Sequence[Lead] = (),
    **settings: Any,
) -> ScreenResult:
    if fundamentals is None:
        fundamentals = [make_fundamentals(item.symbol) for item in summaries]
    config = ScreenConfig(**({"lead_slots": 1} | settings))
    return screen(summaries, fundamentals, known_by=KNOWN_BY, leads=leads, config=config)


def symbols(result: ScreenResult) -> list[str]:
    return [candidate.symbol for candidate in result.candidates]


def market(*momentum: str | None) -> list[PriceSummary]:
    """Stocks A, B, C... that differ only in momentum."""
    return [make_summary(chr(65 + n), momentum=value) for n, value in enumerate(momentum)]


def test_percentile_counts_ties_as_half() -> None:
    population = [Decimal(n) for n in (1, 2, 2, 3)]
    assert [percentile(Decimal(n), population) for n in (0, 1, 2, 3, 4)] == [
        0,
        Decimal("0.125"),
        Decimal("0.5"),
        Decimal("0.875"),
        1,
    ]
    assert percentile(Decimal(1), []) is None


def test_score_is_the_weighted_sum_of_percentiles() -> None:
    result = run(market("0.1", "0.3"))
    assert symbols(result) == ["B", "A"]
    best = result.candidates[0]
    assert [item.contribution for item in best.components] == [
        Decimal("0.225"),
        Decimal("0.175"),
        Decimal("0.175"),
    ]
    assert best.score == Decimal("0.575")
    assert best.reasons[0] == (
        "12-month return excluding the latest month: 30.0%, ahead of 75% of ranked stocks"
    )
    assert [candidate.rank for candidate in result.candidates] == [1, 2]


def test_weights_decide_what_matters() -> None:
    summaries = market("0.9", "0.1")
    companies = [make_fundamentals("A", operating_income=1), make_fundamentals("B")]
    momentum_only = {"momentum_weight": 1, "profitability_weight": 0, "value_weight": 0}
    profit_only = {"momentum_weight": 0, "profitability_weight": 1, "value_weight": 0}
    assert symbols(run(summaries, companies, **momentum_only)) == ["A", "B"]
    assert symbols(run(summaries, companies, **profit_only)) == ["B", "A"]


def test_equal_scores_are_ordered_by_symbol() -> None:
    assert symbols(run(list(reversed(market("0.1", "0.1", "0.1"))))) == ["A", "B", "C"]


@pytest.mark.parametrize(
    ("summary", "exclusion"),
    [
        (make_summary(close="4.99"), Exclusion.PRICE_TOO_LOW),
        (make_summary(volume="9999999"), Exclusion.TOO_ILLIQUID),
    ],
)
def test_filters_apply_to_leads_too(summary: PriceSummary, exclusion: Exclusion) -> None:
    result = run([summary], leads=[Lead(symbol="ACME", reason="Seen in app charts")])
    assert result.candidates == ()
    assert result.excluded == {exclusion: 1}
    (rejected,) = result.rejected_leads
    assert (rejected.exclusion, rejected.lead_reasons) == (exclusion, ("Seen in app charts",))


def test_filter_limits_are_inclusive() -> None:
    assert symbols(run([make_summary(close="5", volume="10000000")])) == ["ACME"]


def test_missing_momentum_scores_below_the_worst_known_value() -> None:
    result = run(market("-0.9", None, "0.5"))
    assert symbols(result) == ["C", "A", "B"]
    last = result.candidates[-1]
    assert last.missing == (Component.MOMENTUM,)
    assert last.components[0].contribution == 0
    assert last.reasons[0].endswith("unknown, scored as zero")


def test_unknown_debt_ranks_no_better_than_high_debt() -> None:
    companies = [
        make_fundamentals("A", total_debt=None),
        make_fundamentals("B", total_debt=900),
        make_fundamentals("C"),
    ]
    result = run(market("0.1", "0.1", "0.1"), companies)
    scores = {candidate.symbol: candidate.score for candidate in result.candidates}
    assert scores["A"] == scores["B"] == scores["C"] - Decimal("0.05")
    assert "flag: debt unknown" in result.candidates[1].reasons


@pytest.mark.parametrize(
    ("company", "note"),
    [
        (None, "no company figures"),
        (make_fundamentals("A", published_at=KNOWN_BY + timedelta(seconds=1)), "not public yet"),
        (make_fundamentals("A", period_end=date(2025, 6, 15)), "too old"),
    ],
)
def test_unusable_company_figures_exclude_a_stock_but_not_a_lead(
    company: Fundamentals | None, note: str
) -> None:
    companies = [make_fundamentals("B")] + ([company] if company else [])
    summaries = market("0.9", "0.1")
    without_lead = run(summaries, companies)
    assert symbols(without_lead) == ["B"]
    assert without_lead.excluded == {Exclusion.TOO_LITTLE_DATA: 1}

    with_lead = run(summaries, companies, [Lead(symbol="A", reason="Popular product")])
    assert symbols(with_lead) == ["B", "A"]
    assert with_lead.excluded == {}
    lead = with_lead.candidates[1]
    assert note in lead.reasons[-1]
    assert lead.lead_reasons == ("Popular product",)
    assert Flag.DEBT_UNKNOWN in lead.flags


def test_unranked_leads_do_not_shift_other_scores() -> None:
    summaries, companies = market("0.9", "0.1"), [make_fundamentals("B")]
    lead = Lead(symbol="A", reason="Popular product")
    assert (
        run(summaries, companies).candidates[0] == run(summaries, companies, [lead]).candidates[0]
    )


def test_list_is_capped_and_holds_places_for_leads() -> None:
    summaries = market("0.5", "0.4", "0.3", "0.2", "0.1")
    leads = [Lead(symbol="D", reason="First"), Lead(symbol="E", reason="Second")]
    result = run(summaries, leads=leads, max_candidates=3)
    assert symbols(result) == ["A", "B", "D"]
    assert [(lead.symbol, lead.exclusion) for lead in result.rejected_leads] == [
        ("E", Exclusion.NO_ROOM)
    ]


def test_a_lead_can_also_earn_its_place() -> None:
    leads = [Lead(symbol=symbol, reason="Idea") for symbol in ("A", "B")]
    result = run(market("0.5", "0.4", "0.3"), leads=leads, max_candidates=2)
    assert symbols(result) == ["A", "B"]
    assert all(candidate.lead_reasons for candidate in result.candidates)


def test_repeated_and_unknown_leads() -> None:
    reasons = ("One", "Two", "One")
    leads = [Lead(symbol="A", reason=reason) for reason in reasons]
    result = run(market("0.5"), leads=[*leads, Lead(symbol="GHOST", reason="Rumour")])
    assert result.candidates[0].lead_reasons == ("One", "Two")
    assert [lead.exclusion for lead in result.rejected_leads] == [Exclusion.NO_PRICE]


@pytest.mark.parametrize(
    "summaries",
    [
        [],
        [make_summary("A"), make_summary("B", as_of=PRICE_DAY - timedelta(days=1))],
        [make_summary("A"), make_summary("A")],
        [make_summary(as_of=date(2025, 12, 27))],
        [make_summary(as_of=date(2026, 1, 2))],
    ],
    ids=["none", "mixed days", "duplicate", "stale", "not final"],
)
def test_unusable_prices_stop_the_screen(summaries: list[PriceSummary]) -> None:
    with pytest.raises(UnusableMarketDataError):
        run(summaries, [])


def test_prices_become_usable_once_final() -> None:
    final = datetime(2026, 1, 1, 9, tzinfo=UTC)
    assert screen([make_summary()], [make_fundamentals()], known_by=final).candidates
    with pytest.raises(UnusableMarketDataError, match="not final"):
        screen([make_summary()], [], known_by=final - timedelta(seconds=1))


def test_duplicate_fundamentals_are_ambiguous() -> None:
    with pytest.raises(ValueError, match="two sets"):
        run(market("0.1"), [make_fundamentals("A"), make_fundamentals("A")])


@pytest.mark.parametrize("settings", [{"value_weight": 0}, {"max_candidates": 5, "lead_slots": 6}])
def test_config_rejects_contradictions(settings: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScreenConfig.model_validate(settings)
