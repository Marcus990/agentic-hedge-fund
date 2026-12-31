"""Finds the numbers and dates in prose and compares them with stored facts.

When it is unclear whether something is a claim, it counts as one. Digits inside
a name ("A380") are skipped, and numbers written as words are not detected.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from hedgefund.domain.research import Fact

EXACT_TOLERANCE = Decimal("0.005")
"""How far a cited number may be from its fact, as a share of the fact."""

ROUNDING_TOLERANCE = Decimal("0.05")
"""The most that rounding in prose may move a number, as a share of the fact."""

_PERCENT_UNITS = frozenset({"%", "percent", "pct"})
_RATIO_UNITS = frozenset({None, "ratio", "fraction", "pure"})
_THOUSAND, _MILLION, _BILLION, _TRILLION = (Decimal(10) ** n for n in (3, 6, 9, 12))
_SCALES = {
    "k": _THOUSAND,
    "thousand": _THOUSAND,
    "m": _MILLION,
    "mm": _MILLION,
    "mn": _MILLION,
    "million": _MILLION,
    "b": _BILLION,
    "bn": _BILLION,
    "billion": _BILLION,
    "t": _TRILLION,
    "tn": _TRILLION,
    "trillion": _TRILLION,
}
_PERCENT_SCALES = {
    "%": Decimal(1),
    "percent": Decimal(1),
    "percentage points": Decimal(1),
    "bps": Decimal("0.01"),
    "basis points": Decimal("0.01"),
}
_UNITS = "|".join(sorted(map(re.escape, _SCALES | _PERCENT_SCALES), key=len, reverse=True))

_LABELS = re.compile(
    r"\b(?:10-[KQ]|8-K|20-F|6-K|13[DGF]|S-1|Forms? [345]|Q[1-4]|S&P 500|Nasdaq[- ]100|"
    r"Russell [123]000)\b",
    re.IGNORECASE,
)
"""Names that contain digits but claim nothing."""

_GLUED_PREFIX = re.compile(r"\b(?:USD|CAD|EUR|GBP|JPY|US|FY)(?=\d)", re.IGNORECASE)
_NUMBER = re.compile(
    r"(?P<minus>(?<![\w)])[-\u2212])?(?P<currency>[$€£¥]\s?)?"
    r"(?<![A-Za-z_\d])(?<!\d\.)(?P<digits>\d+(?:,\d{3}(?!\d))*(?:\.\d+)?|\.\d+)"
    rf"(?:[\s-]?(?P<unit>{_UNITS})(?![A-Za-z]))?",
    re.IGNORECASE,
)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_DATES = (
    re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?!\d)"),
    re.compile(rf"\b{_MONTH}\s+{_DAY}(?!\d)(?:,?\s+(?P<year>\d{{4}})\b)?", re.IGNORECASE),
    re.compile(rf"\b{_DAY}\s+{_MONTH}(?![a-z])(?:,?\s+(?P<year>\d{{4}})\b)?", re.IGNORECASE),
)


@dataclass(frozen=True)
class WrittenNumber:
    text: str
    value: Decimal
    """Size after applying a word such as "million". Percentages stay in percent."""
    step: Decimal
    """The size of one unit in the last written digit."""
    is_percent: bool
    is_negative: bool

    def matches(self, fact_value: Decimal, unit: str | None) -> bool:
        """Whether this could be a rounded way to write a stored value."""
        if self.is_negative and fact_value >= 0:
            return False
        target = abs(fact_value)
        if self.is_percent:
            name = unit.lower() if unit else None
            if name in _RATIO_UNITS:
                target *= 100
            elif name not in _PERCENT_UNITS:
                return False
        rounding = min(self.step / 2, target * ROUNDING_TOLERANCE)
        return abs(self.value - target) <= max(target * EXACT_TOLERANCE, rounding)


@dataclass(frozen=True)
class WrittenDate:
    text: str
    month: int
    day: int
    year: int | None

    def matches(self, other: date) -> bool:
        return (self.month, self.day) == (other.month, other.day) and self.year in {
            None,
            other.year,
        }


@dataclass(frozen=True)
class Prose:
    dates: tuple[WrittenDate, ...]
    years: tuple[int, ...]
    numbers: tuple[WrittenNumber, ...]


def read_prose(text: str) -> Prose:
    remaining = _LABELS.sub(" ", unicodedata.normalize("NFKC", text))
    dates: list[WrittenDate] = []

    def take_date(match: re.Match[str]) -> str:
        found = _to_date(match)
        if found is None:
            return match.group()
        dates.append(found)
        return " "

    for pattern in _DATES:
        remaining = pattern.sub(take_date, remaining)
    remaining = _GLUED_PREFIX.sub(" ", remaining)

    years: list[int] = []
    numbers: list[WrittenNumber] = []
    for match in _NUMBER.finditer(remaining):
        year = _to_year(match)
        if year is None:
            numbers.append(_to_number(match))
        else:
            years.append(year)
    return Prose(tuple(dates), tuple(years), tuple(numbers))


def is_exact(cited: Decimal, fact: Fact) -> bool:
    """Whether a cited number is the fact's value, or appears in its text."""
    if fact.value is not None:
        return _is_close(cited, fact.value)
    if fact.text is None:
        return False
    return any(
        _is_close(cited, -number.value if number.is_negative else number.value)
        for number in read_prose(fact.text).numbers
    )


def unsupported(text: str, facts: Iterable[Fact]) -> tuple[str, ...]:
    """Numbers and dates in `text` that none of `facts` back up."""
    facts = tuple(facts)
    written = read_prose(text)
    sources = [read_prose(fact.text) for fact in facts if fact.text]
    known_dates = known_fact_dates(facts)
    known_years = (
        {known.year for known in known_dates}
        # Annual figures are usually published in the following year.
        | {fact.published_at.year - 1 for fact in facts}
        | {year for source in sources for year in source.years}
    )
    missing = [found.text for found in written.dates if not any(map(found.matches, known_dates))]
    missing += [str(year) for year in written.years if year not in known_years]
    missing += [
        number.text
        for number in written.numbers
        if not any(f.value is not None and number.matches(f.value, f.unit) for f in facts)
        and not any(_same(number, other) for source in sources for other in source.numbers)
    ]
    return tuple(missing)


def known_fact_dates(facts: Iterable[Fact]) -> frozenset[date]:
    """When facts were published, and complete dates written in their text."""
    dates: set[date] = set()
    for fact in facts:
        dates.add(fact.published_at.date())
        dates.update(
            date(found.year, found.month, found.day)
            for found in read_prose(fact.text or "").dates
            if found.year is not None
        )
    return frozenset(dates)


def _same(number: WrittenNumber, source: WrittenNumber) -> bool:
    return number.is_percent == source.is_percent and number.matches(
        -source.value if source.is_negative else source.value,
        "percent" if source.is_percent else None,
    )


def _is_close(cited: Decimal, actual: Decimal) -> bool:
    return abs(cited - actual) <= abs(actual) * EXACT_TOLERANCE


def _to_date(match: re.Match[str]) -> WrittenDate | None:
    month_text, year_text = match["month"], match["year"]
    month = int(month_text) if month_text.isdigit() else _MONTHS.index(month_text[:3].lower()) + 1
    year, day = int(year_text) if year_text else None, int(match["day"])
    try:
        date(year or 2000, month, day)  # 2000 is a leap year, so February 29 is allowed.
    except ValueError:
        return None
    return WrittenDate(match.group().strip(), month, day, year)


def _to_year(match: re.Match[str]) -> int | None:
    digits = match["digits"]
    is_plain = not (match["minus"] or match["currency"] or match["unit"])
    if is_plain and re.fullmatch(r"(?:19|20)\d\d", digits):
        return int(digits)
    return None


def _to_number(match: re.Match[str]) -> WrittenNumber:
    digits = match["digits"].replace(",", "")
    unit = (match["unit"] or "").lower()
    scale = _SCALES.get(unit) or _PERCENT_SCALES.get(unit) or Decimal(1)
    decimals = len(digits.partition(".")[2])
    return WrittenNumber(
        text=match.group().strip(),
        value=Decimal(digits) * scale,
        step=Decimal(1).scaleb(-decimals) * scale,
        is_percent=unit in _PERCENT_SCALES,
        is_negative=match["minus"] is not None,
    )
