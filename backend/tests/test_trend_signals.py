import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.collectors.trends.changes import Change, NotEnoughHistory
from hedgefund.collectors.trends.products import Product, ProductMap
from hedgefund.collectors.trends.signals import TrendResult, find_trends
from hedgefund.db.facts import FactRepository
from hedgefund.db.trends import TrendReading, TrendRepository, TrendSnapshot


def make_products(source: str, *, confidence: str = "0.9") -> ProductMap:
    product = {
        "name": "Acme Game",
        "company": "Acme Corp",
        "symbol": "ACME",
        "confidence": confidence,
        "valid_from": date(2025, 1, 1),
        "valid_to": date(2026, 12, 31),
        "references": ("https://example.com/acme",),
        "tracked": ({"source": source, "item": "10"},),
    }
    return ProductMap([Product.model_validate(product)])


def save(
    repository: TrendRepository,
    source: str,
    series: str,
    observed_at: datetime,
    values: dict[str, int],
    *,
    lag: int = 0,
) -> None:
    repository.add(
        TrendSnapshot(
            source=source,
            series=series,
            day=observed_at.date() - timedelta(days=lag),
            observed_at=observed_at,
            readings=tuple(
                TrendReading(item=item, label="Untrusted name", value=Decimal(value))
                for item, value in values.items()
            ),
        )
    )


def save_steam(
    repository: TrendRepository, now: datetime, *, recent: int, days: int = 63, hours: int = 0
) -> None:
    for age in range(days):
        observed = now - timedelta(days=age) + timedelta(hours=hours if age >= 7 else 0)
        save(repository, "steam", "10", observed, {"10": recent if age < 7 else 1000})


@pytest.fixture
def repository(database: sqlite3.Connection) -> TrendRepository:
    return TrendRepository(database)


def find_one(repository: TrendRepository, products: ProductMap, now: datetime) -> TrendResult:
    (result,) = find_trends(repository, products, today=now.date())
    return result


def test_a_rise_becomes_facts_and_a_lead(
    database: sqlite3.Connection, repository: TrendRepository, now: datetime
) -> None:
    save_steam(repository, now, recent=3000)
    result = find_one(repository, make_products("steam"), now)
    assert result.lead is not None
    assert result.lead.symbol == "ACME"
    assert "Acme Game (Acme Corp) averaged 3,000 players online" in result.lead.reason
    assert "against 1,000 expected" in result.lead.reason
    assert "revenue is unknown" in result.lead.reason
    assert [(f.metric, f.value, f.symbol) for f in result.facts] == [
        ("steam_players_7_day_average", 3000, "ACME"),
        ("steam_players_expected_average", 1000, "ACME"),
    ]
    assert {f.source_url for f in result.facts} == {"https://store.steampowered.com/app/10"}
    assert {f.published_at for f in result.facts} == {now}
    assert {f.text for f in result.facts} == {f"as of {now.date()}"}

    facts = FactRepository(database)
    assert facts.add_many(result.facts) == 2
    assert facts.add_many(find_one(repository, make_products("steam"), now).facts) == 0


def test_a_fall_is_recorded_but_suggests_no_stock(
    repository: TrendRepository, now: datetime
) -> None:
    save_steam(repository, now, recent=100)
    result = find_one(repository, make_products("steam"), now)
    assert len(result.facts) == 2
    assert result.lead is None


def test_ordinary_days_produce_nothing(repository: TrendRepository, now: datetime) -> None:
    save_steam(repository, now, recent=1000)
    result = find_one(repository, make_products("steam"), now)
    assert isinstance(result.outcome, Change)
    assert (result.facts, result.lead) == ((), None)


def test_uncertain_and_expired_links_never_name_a_stock(
    repository: TrendRepository, now: datetime
) -> None:
    save_steam(repository, now, recent=3000)
    uncertain = find_one(repository, make_products("steam", confidence="0.5"), now)
    assert isinstance(uncertain.outcome, Change)
    assert uncertain.outcome.is_unusual
    assert (uncertain.facts, uncertain.lead) == ((), None)

    later = datetime(2027, 1, 1, 14, tzinfo=now.tzinfo)
    save_steam(repository, later, recent=3000)
    expired = find_one(repository, make_products("steam"), later)
    assert isinstance(expired.outcome, Change)
    assert (expired.facts, expired.lead) == ((), None)


def test_short_history_is_reported(repository: TrendRepository, now: datetime) -> None:
    assert isinstance(find_one(repository, make_products("steam"), now).outcome, NotEnoughHistory)
    save_steam(repository, now, recent=3000, days=20)
    result = find_one(repository, make_products("steam"), now)
    assert isinstance(result.outcome, NotEnoughHistory)
    assert (result.facts, result.lead) == ((), None)


@pytest.mark.parametrize(("hours", "comparable"), [(2, True), (3, False), (-3, False)])
def test_player_counts_from_other_times_of_day_are_not_compared(
    repository: TrendRepository, now: datetime, hours: int, comparable: bool
) -> None:
    save_steam(repository, now, recent=3000, hours=hours)
    result = find_one(repository, make_products("steam"), now)
    assert isinstance(result.outcome, Change) is comparable


def test_times_either_side_of_midnight_are_close(
    repository: TrendRepository, now: datetime
) -> None:
    late = now.replace(hour=23)
    for age in range(63):
        observed = late - timedelta(days=age) + timedelta(hours=2 if age % 2 else 0)
        save(repository, "steam", "10", observed, {"10": 1000}, lag=1 if age % 2 else 0)
    assert isinstance(find_one(repository, make_products("steam"), late).outcome, Change)


def test_entering_a_chart_is_a_rise(repository: TrendRepository, now: datetime) -> None:
    for age in range(63):
        entered = {"10": 1} if age < 7 else {}
        others = {str(100 + n): n + 2 for n in range(49)}
        save(repository, "apple_charts", "top-free", now - timedelta(days=age), entered | others)
    free, paid = find_trends(repository, make_products("apple_charts"), today=now.date())
    assert isinstance(free.outcome, Change)
    assert (free.outcome.recent, free.outcome.expected) == (50, 0)
    assert free.lead is not None
    assert isinstance(paid.outcome, NotEnoughHistory)


def test_wikipedia_is_judged_on_the_last_complete_day(
    repository: TrendRepository, now: datetime
) -> None:
    for age in range(63):
        views = 5000 if age < 7 else 1000
        save(repository, "wikipedia", "10", now - timedelta(days=age), {"10": views}, lag=1)
    result = find_one(repository, make_products("wikipedia"), now)
    assert isinstance(result.outcome, Change)
    assert result.outcome.as_of == now.date() - timedelta(days=1)
    assert result.lead is not None
