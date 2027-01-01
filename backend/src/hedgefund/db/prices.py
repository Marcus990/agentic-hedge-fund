"""Storage and aggregation of whole-market daily prices.

Bars are stored exactly as traded, never split-adjusted. A source that adjusts
history rewrites it after every split, so bars fetched before and after a split
would silently disagree. Unadjusted bars never change. Splits are stored beside
them and applied when read, using only splits effective by the requested day,
so the same question always gets the same answer.
"""

import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from hedgefund.db.connection import transaction

_PRICE_SCALE = 1_000_000
_SATURDAY = 5


class PriceHistoryError(RuntimeError):
    """Stored prices or splits cannot support the requested calculation."""


@dataclass(frozen=True, slots=True)
class PriceBar:
    """One symbol's unadjusted trading day.

    A light dataclass, because one market day holds about 10,000 of them.
    """

    symbol: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self) -> None:
        values = (self.open, self.high, self.low, self.close, self.volume)
        if not all(value.is_finite() for value in values):
            raise ValueError("bar values must be finite")
        if not 0 < self.low <= min(self.open, self.close):
            raise ValueError("low must be positive and no higher than open or close")
        if self.high < max(self.open, self.close):
            raise ValueError("high must be no lower than open or close")
        if self.volume < 0:
            raise ValueError("volume must not be negative")


@dataclass(frozen=True, slots=True)
class TradingDay:
    day: date
    close: Decimal
    dollar_volume: Decimal
    """At the close. A split changes neither side of it, so old days stay comparable."""


@dataclass(frozen=True, slots=True)
class Split:
    """`split_from` old shares became `split_to` new shares on `execution_date`."""

    id: str
    symbol: str
    execution_date: date
    split_from: Decimal
    split_to: Decimal

    def __post_init__(self) -> None:
        if not (self.split_from.is_finite() and self.split_to.is_finite()):
            raise ValueError("split terms must be finite")
        if self.split_from <= 0 or self.split_to <= 0:
            raise ValueError("split terms must be positive")


@dataclass(frozen=True, slots=True)
class SplitHistory:
    """One symbol's splits over a known date range, for restating old values."""

    since: date
    through: date
    splits: tuple[Split, ...] = ()

    def share_factor(self, start: date) -> Decimal | None:
        """Shares at the close of `through` for each share held at the close of `start`.

        None means the answer is unknown because `start` precedes the range.
        """
        if not self.since <= start <= self.through:
            return None
        factor = Decimal(1)
        for split in self.splits:
            if start < split.execution_date <= self.through:
                factor *= split.split_to / split.split_from
        return factor


@dataclass(frozen=True)
class SummaryWindows:
    """Lengths in trading days, counted back from the summary day."""

    momentum: int = 252
    momentum_skip: int = 21
    liquidity: int = 20
    min_traded_fraction: Decimal = field(default=Decimal("0.9"))

    def __post_init__(self) -> None:
        if not 0 < self.momentum_skip < self.momentum:
            raise ValueError("momentum_skip must be positive and shorter than momentum")
        if not 0 < self.liquidity <= self.momentum:
            raise ValueError("liquidity must be positive and no longer than momentum")
        if not 0 <= self.min_traded_fraction <= 1:
            raise ValueError("min_traded_fraction must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class PriceSummary:
    """What the screener needs to know about one symbol's prices.

    `momentum` is the split-adjusted return from the start of the window until
    `momentum_skip` days ago. None means there was too little trading to measure.
    """

    symbol: str
    as_of: date
    close: Decimal
    average_dollar_volume: Decimal
    momentum: Decimal | None
    splits: SplitHistory


_ONE_SYMBOL = """
    SELECT price_bars.day, price_bars.close, price_bars.volume FROM price_days
    CROSS JOIN price_bars ON price_bars.day = price_days.day AND price_bars.symbol = ?
"""
"""Bars are sorted by day, then symbol. Going day by day finds one symbol directly,
instead of reading the whole market. CROSS JOIN makes SQLite keep that order."""


class PriceRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def record_open_day(self, day: date, bars: Iterable[PriceBar], retrieved_at: datetime) -> int:
        """Store one complete trading day, or nothing if any part fails."""
        rows = [
            (
                day.isoformat(),
                bar.symbol,
                *(_to_scaled(p) for p in (bar.open, bar.high, bar.low, bar.close)),
                _round(bar.volume),
            )
            for bar in bars
        ]
        with transaction(self._connection):
            self._insert_day(day, "open", len(rows), retrieved_at)
            self._connection.executemany(
                "INSERT INTO price_bars VALUES (?, ?, ?, ?, ?, ?, ?)", rows
            )
        return len(rows)

    def record_closed_day(self, day: date, retrieved_at: datetime) -> None:
        with transaction(self._connection):
            self._insert_day(day, "closed", 0, retrieved_at)

    def note_gap(self, day: date, seen_at: datetime) -> datetime:
        """Remember that the source had no complete answer. Returns when that began."""
        self._connection.execute(
            "INSERT INTO price_gaps (day, first_seen) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (day.isoformat(), seen_at.isoformat()),
        )
        row = self._connection.execute(
            "SELECT first_seen FROM price_gaps WHERE day = ?", _iso(day)
        ).fetchone()
        return datetime.fromisoformat(row["first_seen"])

    def recorded_days(self, start: date, end: date) -> frozenset[date]:
        """Days in the range whose outcome, open or closed, is final."""
        rows = self._connection.execute(
            "SELECT day FROM price_days WHERE day BETWEEN ? AND ?", _iso(start, end)
        )
        return frozenset(date.fromisoformat(row["day"]) for row in rows)

    def latest_open_day(self) -> date | None:
        row = self._connection.execute(
            "SELECT max(day) AS day FROM price_days WHERE status = 'open'"
        ).fetchone()
        return None if row["day"] is None else date.fromisoformat(row["day"])

    def nearest_bar_count(self, day: date) -> int | None:
        """Bars on the closest stored trading day: a yardstick for completeness."""
        row = self._connection.execute(
            "SELECT bar_count FROM price_days WHERE status = 'open' "
            "ORDER BY abs(julianday(day) - julianday(?)), day LIMIT 1",
            _iso(day),
        ).fetchone()
        return None if row is None else int(row["bar_count"])

    def bar(self, symbol: str, day: date) -> PriceBar | None:
        row = self._connection.execute(
            "SELECT * FROM price_bars WHERE day = ? AND symbol = ?", (day.isoformat(), symbol)
        ).fetchone()
        if row is None:
            return None
        return PriceBar(
            symbol=symbol,
            open=_from_scaled(row["open"]),
            high=_from_scaled(row["high"]),
            low=_from_scaled(row["low"]),
            close=_from_scaled(row["close"]),
            volume=Decimal(row["volume"]),
        )

    def last_close(self, symbol: str, through: date) -> tuple[date, Decimal] | None:
        """The newest close, however old, on the share basis of `through`."""
        row = self._connection.execute(
            f"{_ONE_SYMBOL} WHERE price_days.day <= ? ORDER BY price_days.day DESC LIMIT 1",
            (symbol, *_iso(through)),
        ).fetchone()
        if row is None:
            return None
        day, price = date.fromisoformat(row["day"]), _from_scaled(row["close"])
        for split in self._splits_of(symbol):
            if day < split.execution_date <= through:
                price *= split.split_from / split.split_to
        return day, price

    def closes(self, symbol: str, start: date, end: date) -> dict[date, Decimal]:
        """Closing prices by day, all on the share basis of `end`."""
        return {item.day: item.close for item in self.trading(symbol, start, end)}

    def trading(self, symbol: str, start: date, end: date) -> tuple[TradingDay, ...]:
        """Each day that the symbol traded, oldest first, on the share basis of `end`."""
        since = self._split_coverage(start, end)
        splits = tuple(s for s in self._splits_of(symbol) if s.execution_date <= end)
        history = SplitHistory(since, end, splits)
        rows = self._connection.execute(
            f"{_ONE_SYMBOL} WHERE price_days.day BETWEEN ? AND ? ORDER BY price_days.day",
            (symbol, *_iso(start, end)),
        )
        found = []
        for row in rows:
            day = date.fromisoformat(row["day"])
            factor = history.share_factor(day)
            assert factor is not None  # noqa: S101 - the coverage was checked
            close = _from_scaled(row["close"])
            found.append(TradingDay(day, close / factor, close * row["volume"]))
        return tuple(found)

    def has_split(self, symbol: str, *, after: date, through: date) -> bool:
        """Whether a price from `after` is on a different share basis than `through`."""
        row = self._connection.execute(
            "SELECT 1 FROM stock_splits WHERE symbol = ? AND execution_date > ? "
            "AND execution_date <= ? LIMIT 1",
            (symbol, *_iso(after, through)),
        ).fetchone()
        return row is not None

    def replace_splits(
        self, splits: Iterable[Split], *, since: date, through: date, retrieved_at: datetime
    ) -> None:
        """Replace every split with a fresh list, so cancelled ones disappear."""
        rows = [
            (s.id, s.symbol, s.execution_date.isoformat(), str(s.split_from), str(s.split_to))
            for s in splits
        ]
        with transaction(self._connection):
            self._connection.execute("DELETE FROM stock_splits")
            self._connection.executemany("INSERT INTO stock_splits VALUES (?, ?, ?, ?, ?)", rows)
            self._connection.execute(
                "INSERT OR REPLACE INTO split_coverage VALUES (1, ?, ?, ?)",
                (*_iso(since, through), retrieved_at.isoformat()),
            )

    def splits(self) -> tuple[Split, ...]:
        """Every known split, including announced ones that have not happened yet."""
        rows = self._connection.execute("SELECT * FROM stock_splits ORDER BY execution_date, id")
        return tuple(_split(row) for row in rows)

    def _splits_of(self, symbol: str) -> tuple[Split, ...]:
        rows = self._connection.execute(
            "SELECT * FROM stock_splits WHERE symbol = ? ORDER BY execution_date, id", (symbol,)
        )
        return tuple(_split(row) for row in rows)

    def earliest_day(self) -> date | None:
        row = self._connection.execute("SELECT min(day) AS day FROM price_days").fetchone()
        return None if row["day"] is None else date.fromisoformat(row["day"])

    def summarize(
        self, as_of: date, windows: SummaryWindows | None = None
    ) -> tuple[PriceSummary, ...]:
        """Summarize every symbol that traded on `as_of`, ordered by symbol.

        SQLite does the aggregation, so memory grows with the number of symbols,
        not bars. Raises `PriceHistoryError` if a day in the window is missing
        or the splits are out of date.
        """
        windows = windows or SummaryWindows()
        days = self._trading_days(as_of, windows.momentum + 1)
        start, recent = days[0], days[-1 - windows.momentum_skip]
        since, splits = self._splits(start, as_of)
        rows = self._connection.execute(
            """
            SELECT symbol,
                   count(*) AS traded_days,
                   max(close) FILTER (WHERE day = :as_of) AS close,
                   max(close) FILTER (WHERE day = :start) AS start_close,
                   max(close) FILTER (WHERE day = :recent) AS recent_close,
                   sum(close * volume / :scale) FILTER (WHERE day >= :liquid) AS dollar_volume
            FROM price_bars
            WHERE day BETWEEN :start AND :as_of
            GROUP BY symbol
            HAVING max(close) FILTER (WHERE day = :as_of) IS NOT NULL
            ORDER BY symbol
            """,
            {
                "as_of": as_of.isoformat(),
                "start": start.isoformat(),
                "recent": recent.isoformat(),
                "liquid": days[-windows.liquidity].isoformat(),
                "scale": _PRICE_SCALE,
            },
        )
        min_traded_days = windows.min_traded_fraction * len(days)
        summaries = []
        for row in rows:
            history = SplitHistory(since, as_of, splits.get(row["symbol"], ()))
            enough = row["traded_days"] >= min_traded_days
            summaries.append(
                PriceSummary(
                    symbol=row["symbol"],
                    as_of=as_of,
                    close=_from_scaled(row["close"]),
                    average_dollar_volume=Decimal(row["dollar_volume"]) / windows.liquidity,
                    momentum=_momentum(row, history, start, recent) if enough else None,
                    splits=history,
                )
            )
        return tuple(summaries)

    def _insert_day(self, day: date, status: str, count: int, retrieved_at: datetime) -> None:
        self._connection.execute(
            "INSERT INTO price_days VALUES (?, ?, ?, ?)",
            (day.isoformat(), status, count, retrieved_at.isoformat()),
        )

    def _trading_days(self, as_of: date, count: int) -> list[date]:
        """The last `count` trading days, proven to have no unrecorded weekday between."""
        rows = self._connection.execute(
            "SELECT day FROM price_days WHERE status = 'open' AND day <= ? "
            "ORDER BY day DESC LIMIT ?",
            (as_of.isoformat(), count),
        )
        days = sorted(date.fromisoformat(row["day"]) for row in rows)
        if not days or days[-1] != as_of:
            raise PriceHistoryError(f"{as_of} is not a stored trading day")
        if len(days) < count:
            raise PriceHistoryError(f"need {count} trading days up to {as_of}, have {len(days)}")
        missing = set(weekdays(days[0], as_of)) - self.recorded_days(days[0], as_of)
        if missing:
            raise PriceHistoryError(f"{len(missing)} days not collected, first {min(missing)}")
        return days

    def _split_coverage(self, start: date, as_of: date) -> date:
        """The first day with known splits, once the whole range is proven to be known."""
        coverage = self._connection.execute("SELECT since, through FROM split_coverage").fetchone()
        if coverage is None:
            raise PriceHistoryError("splits have not been collected")
        since, through = (date.fromisoformat(coverage[key]) for key in ("since", "through"))
        if since > start or through < as_of:
            raise PriceHistoryError(f"splits cover {since} to {through}, need {start} to {as_of}")
        return since

    def _splits(self, start: date, as_of: date) -> tuple[date, Mapping[str, tuple[Split, ...]]]:
        since = self._split_coverage(start, as_of)
        found: defaultdict[str, tuple[Split, ...]] = defaultdict(tuple)
        for split in self.splits():
            if split.execution_date <= as_of:
                found[split.symbol] += (split,)
        return since, found


def _split(row: sqlite3.Row) -> Split:
    return Split(
        row["id"],
        row["symbol"],
        date.fromisoformat(row["execution_date"]),
        Decimal(row["split_from"]),
        Decimal(row["split_to"]),
    )


def weekdays(start: date, end: date) -> list[date]:
    """Monday to Friday dates in the range, including both ends."""
    days = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return [day for day in days if day.weekday() < _SATURDAY]


def _momentum(row: sqlite3.Row, history: SplitHistory, start: date, recent: date) -> Decimal | None:
    start_factor, recent_factor = history.share_factor(start), history.share_factor(recent)
    if None in (row["start_close"], row["recent_close"]) or not (start_factor and recent_factor):
        return None
    # A holder's value is price times shares, so share growth offsets the lower price.
    growth = Decimal(row["recent_close"]) / Decimal(row["start_close"])
    return growth * start_factor / recent_factor - 1


def _iso(*days: date) -> tuple[str, ...]:
    return tuple(day.isoformat() for day in days)


def _round(value: Decimal) -> int:
    return int(value.to_integral_value(ROUND_HALF_EVEN))


def _to_scaled(price: Decimal) -> int:
    return _round(price * _PRICE_SCALE)


def _from_scaled(value: int) -> Decimal:
    return Decimal(value) / _PRICE_SCALE
