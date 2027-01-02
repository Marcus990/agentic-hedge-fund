"""Recent articles about a company, as facts that an agent may weigh but not trust."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from hedgefund.domain.research import Fact

SOURCE = "news"
LOOKBACK = timedelta(days=14)

_MOST_ARTICLES = 8
_MOST_COMPANIES = 5
"""An article that names more is a list or a market summary, not about this company."""
_LONGEST_SUMMARY = 600
_RELEASE_SERVICES = ("globenewswire", "business wire", "businesswire", "pr newswire", "prnewswire")


@dataclass(frozen=True)
class Article:
    id: str
    publisher: str
    title: str
    summary: str
    url: str | None
    symbols: frozenset[str]
    published_at: datetime

    @property
    def is_release(self) -> bool:
        """Whether a company or its lawyers paid to publish it."""
        return self.publisher.lower().startswith(_RELEASE_SERVICES)


def news_since(now: datetime) -> date:
    return (now - LOOKBACK).date()


def news_facts(symbol: str, articles: Iterable[Article], now: datetime) -> tuple[Fact, ...]:
    """Articles about this company, newest first and once for each headline.

    If there are many, the company's own releases and the most focused articles stay.
    """
    newest: dict[str, Article] = {}
    for article in sorted(articles, key=lambda item: item.published_at, reverse=True):
        is_about_it = symbol in article.symbols and len(article.symbols) <= _MOST_COMPANIES
        if is_about_it and now - LOOKBACK <= article.published_at <= now:
            newest.setdefault(article.title.casefold(), article)
    # Sorting keeps the newest first among equals.
    best = sorted(newest.values(), key=_distance)[:_MOST_ARTICLES]
    return tuple(_fact(symbol, article, now) for article in newest.values() if article in best)


def _distance(article: Article) -> int:
    """How far an article is from being only about one company."""
    return 0 if article.is_release else max(len(article.symbols) - 1, 1)


def _fact(symbol: str, article: Article, now: datetime) -> Fact:
    text = f"{article.publisher}: {article.title}\n{_shorten(article.summary)}".strip()
    # Publishers edit articles, and an edited one is a new fact.
    content = "|".join((article.id, text, str(article.url), article.published_at.isoformat()))
    return Fact(
        id=f"{SOURCE}:{hashlib.sha256(content.encode()).hexdigest()[:16]}:{symbol}",
        symbol=symbol,
        source=SOURCE,
        source_url=article.url,
        metric="news.release" if article.is_release else "news.article",
        text=text,
        published_at=article.published_at,
        retrieved_at=now,
    )


def _shorten(text: str) -> str:
    """Ends at a whole word, so that no number is cut in half."""
    if len(text) <= _LONGEST_SUMMARY:
        return text
    return f"{text[:_LONGEST_SUMMARY].rsplit(maxsplit=1)[0]} …"
