"""Collects the industry code and exchange of each symbol from the SEC."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from pydantic import BaseModel

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecClient, SecFormatError
from hedgefund.collectors.sec.companies import Company, CompanyDirectory, ticker_key
from hedgefund.collectors.sec.events import submissions_url
from hedgefund.collectors.sec.failures import PageFailures
from hedgefund.db.securities import SecurityRecord, SecurityRepository

_log = logging.getLogger(__name__)


class _Entity(BaseModel):
    cik: int
    sic: str | None = None
    tickers: list[str]
    exchanges: list[str | None]


@dataclass(frozen=True)
class Refresh:
    updated: tuple[str, ...]
    unknown: tuple[str, ...]
    """Symbols the SEC does not list. Any earlier record was removed."""
    failed: tuple[str, ...]
    """Symbols whose data could not be read. Any earlier record stays, and still expires."""


def refresh_securities(
    client: SecClient,
    companies: CompanyDirectory,
    repository: SecurityRepository,
    symbols: Iterable[str],
    clock: Clock,
    *,
    refresh_after: timedelta,
) -> Refresh:
    """Update records that are missing or older than `refresh_after`.

    Use a shorter time here than the age at which records expire, so that one failed run
    does not leave every symbol unknown.
    """
    updated, unknown, failed = [], [], []
    failures = PageFailures()
    for symbol in dict.fromkeys(symbols):
        company = companies.find(symbol)
        if company is None:
            repository.remove(symbol)
            unknown.append(symbol)
            continue
        now = clock.now()
        stored = repository.get(symbol)
        if stored is not None and stored.cik != company.cik:
            repository.remove(symbol)  # It describes the symbol's previous owner.
        elif stored is not None and timedelta(0) <= now - stored.retrieved_at < refresh_after:
            continue
        try:
            entity = _fetch(client, company)
        except (SecFormatError, SourceError) as error:
            failures.skip_or_raise(error)
            _log.warning("could not read the SEC profile of %s: %s", symbol, error)
            failed.append(symbol)
            continue
        failures.page_was_read()
        repository.save(
            SecurityRecord(
                symbol=symbol,
                cik=company.cik,
                sic=int(entity.sic) if entity.sic else None,
                exchange=_exchange(entity, symbol),
                retrieved_at=now,
            )
        )
        updated.append(symbol)
    return Refresh(tuple(updated), tuple(unknown), tuple(failed))


def _fetch(client: SecClient, company: Company) -> _Entity:
    url = submissions_url(company.cik)
    try:
        entity = _Entity.model_validate(client.get_json(url))
    except ValueError as error:
        raise SecFormatError(f"{url} has an unexpected structure") from error
    if (
        entity.cik != company.cik
        or len(entity.tickers) != len(entity.exchanges)
        or (entity.sic and not entity.sic.isdecimal())
    ):
        raise SecFormatError(f"{url} has inconsistent company details")
    return entity


def _exchange(entity: _Entity, symbol: str) -> str | None:
    """The exchange of this exact symbol. One company can have others listed elsewhere."""
    found = {
        exchange
        for ticker, exchange in zip(entity.tickers, entity.exchanges, strict=True)
        if ticker_key(ticker) == ticker_key(symbol)
    }
    return (found.pop() or None) if len(found) == 1 else None
