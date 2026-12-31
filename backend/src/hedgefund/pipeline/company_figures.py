"""Keeps the company figures behind the market screen reasonably fresh.

One SEC file per company is far too much to download for the whole market every
day. Each run therefore refreshes a limited number, most useful first, and the
screen treats companies that are still missing as unknown.
"""

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from http import HTTPStatus

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecClient, SecFormatError, public_at
from hedgefund.collectors.sec.companies import CompanyDirectory
from hedgefund.collectors.sec.failures import PageFailures
from hedgefund.collectors.sec.fundamentals import Figure, Result, fundamentals_as_of
from hedgefund.collectors.sec.metrics import Metric
from hedgefund.collectors.sec.xbrl import Observation, fetch_observations
from hedgefund.db.company_figures import CompanyFiguresRepository, StoredFigures
from hedgefund.screener.models import Fundamentals, ShareCount

_log = logging.getLogger(__name__)
_YEAR = timedelta(days=365)
_RETRY_AFTER = timedelta(days=1)


@dataclass(frozen=True)
class RefreshPlan:
    max_companies: int = 400
    max_age: timedelta = timedelta(days=30)


@dataclass(frozen=True)
class FiguresReport:
    refreshed: int
    unusable: int
    waiting: int
    """Companies due for a refresh that did not fit in this run."""


def refresh_figures(
    client: SecClient,
    companies: CompanyDirectory,
    repository: CompanyFiguresRepository,
    symbols: Sequence[str],
    clock: Clock,
    *,
    plan: RefreshPlan,
) -> FiguresReport:
    """Refresh the companies that need it. Pass `symbols` with the most useful first.

    Companies without any figures come before those whose figures are merely old.
    Each one is saved at once, so a failure keeps the work done so far. If a
    company becomes unreadable, its earlier figures stay until the screen finds
    them too old. A page that the SEC failed to send is due again after a day.
    """
    now = clock.now()
    known = [company for symbol in symbols if (company := companies.find(symbol)) is not None]
    # A symbol can pass to another company, whose figures are then missing.
    stored = {
        symbol: figures
        for symbol, figures in repository.all().items()
        if (company := companies.find(symbol)) is not None and company.cik == figures.cik
    }
    missing = [company for company in known if company.symbol not in stored]
    old = [
        company
        for company in known
        if company.symbol in stored and now - stored[company.symbol].retrieved_at > plan.max_age
    ]
    due = [*missing, *old]
    unusable = 0
    failures = PageFailures()
    for company in due[: plan.max_companies]:
        figures, retrieved_at = None, clock.now()
        try:
            observations = fetch_observations(client, company)
        except (SecFormatError, SourceError) as error:
            failures.skip_or_raise(error)
            _log.info("no usable figures for %s: %s", company.symbol, error)
            if isinstance(error, SourceError) and error.status != HTTPStatus.NOT_FOUND:
                retrieved_at -= plan.max_age - _RETRY_AFTER
        else:
            failures.page_was_read()
            figures = to_fundamentals(company.symbol, observations, retrieved_at)
        unusable += figures is None
        if figures is not None:
            body: str | None = figures.model_dump_json()
        else:
            earlier = stored.get(company.symbol)
            body = None if earlier is None else earlier.body
        repository.save(company.symbol, StoredFigures(company.cik, body, retrieved_at))
    refreshed = min(len(due), plan.max_companies)
    return FiguresReport(refreshed, unusable, len(due) - refreshed)


def stored_fundamentals(repository: CompanyFiguresRepository) -> tuple[Fundamentals, ...]:
    return tuple(
        Fundamentals.model_validate_json(figures.body)
        for figures in repository.all().values()
        if figures.body is not None
    )


def to_fundamentals(
    symbol: str, observations: Iterable[Observation], known_by: datetime
) -> Fundamentals | None:
    """Translate SEC figures for the screen, or None without a current balance sheet.

    Reports restate share counts for splits up to the day they are filed, so each
    count is dated by its filing. Last year's count is read as it stood then.
    """
    observations = tuple(observations)
    current = fundamentals_as_of(observations, known_by)
    assets = _figure(current, Metric.ASSETS)
    if assets is None:
        return None
    debt = _value(current, Metric.DEBT)
    figures = [figure for figure in current.values() if isinstance(figure, Figure)]
    return Fundamentals(
        symbol=symbol,
        period_end=assets.period.end,
        published_at=public_at(max(figure.filed for figure in figures)),
        operating_income=_value(current, Metric.OPERATING_INCOME),
        net_income=_value(current, Metric.NET_INCOME),
        total_assets=_positive(assets.value),
        total_debt=None if debt is None or debt < 0 else debt,
        shares=_shares(current),
        prior_shares=_shares(fundamentals_as_of(observations, known_by - _YEAR)),
    )


def _figure(results: Mapping[str, Result], metric: Metric) -> Figure | None:
    result = results[metric]
    return result if isinstance(result, Figure) else None


def _value(results: Mapping[str, Result], metric: Metric) -> Decimal | None:
    figure = _figure(results, metric)
    return None if figure is None else figure.value


def _shares(results: Mapping[str, Result]) -> ShareCount | None:
    figure = _figure(results, Metric.DILUTED_SHARES)
    if figure is None or figure.value <= 0:
        return None
    return ShareCount(count=figure.value, as_of=figure.filed)


def _positive(value: Decimal) -> Decimal | None:
    return value if value > 0 else None
