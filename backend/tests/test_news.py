from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hedgefund.collectors.news import LOOKBACK, Article, news_facts


@pytest.fixture
def article(now: datetime) -> Article:
    return Article(
        id="0123456789abcdefXYZ",
        publisher="Paper",
        title="Acme wins a deal",
        summary="It is worth $5 million.",
        url="https://example.com/a",
        symbols=frozenset({"ACME"}),
        published_at=now - timedelta(days=1),
    )


def test_an_article_becomes_a_fact_with_its_source(article: Article, now: datetime) -> None:
    [fact] = news_facts("ACME", [article], now)
    assert (fact.symbol, fact.source, fact.metric) == ("ACME", "news", "news.article")
    assert fact.text == "Paper: Acme wins a deal\nIt is worth $5 million."
    assert fact.source_url == "https://example.com/a"
    assert (fact.published_at, fact.retrieved_at) == (article.published_at, now)


def test_what_a_company_paid_for_is_marked(article: Article, now: datetime) -> None:
    [fact] = news_facts("ACME", [replace(article, publisher="GlobeNewswire Inc.")], now)
    assert fact.metric == "news.release"


def test_only_recent_articles_about_the_company_count(article: Article, now: datetime) -> None:
    others = frozenset({"A", "B", "C", "D"})
    unwanted = [
        replace(article, title="list", symbols=others | {"ACME", "E"}),
        replace(article, title="other", symbols=others),
        replace(article, title="old", published_at=now - LOOKBACK - timedelta(seconds=1)),
        replace(article, title="future", published_at=now + timedelta(seconds=1)),
    ]
    assert news_facts("ACME", unwanted, now) == ()
    assert news_facts("ACME", [replace(article, symbols=others | {"ACME"})], now)


def test_keeps_the_newest_of_many_and_each_headline_once(article: Article, now: datetime) -> None:
    many = [
        replace(article, id=f"{n:016}", title=f"Story {n}", published_at=now - timedelta(hours=n))
        for n in range(20)
    ]
    again = replace(many[0], id="again", title="STORY 0", published_at=now - timedelta(days=2))
    facts = news_facts("ACME", [again, *reversed(many)], now)
    titles = [str(fact.text).strip() for fact in facts]
    assert [title.split("\n")[0] for title in titles] == [f"Paper: Story {n}" for n in range(8)]


def test_a_long_summary_ends_at_a_whole_word(article: Article, now: datetime) -> None:
    [fact] = news_facts("ACME", [replace(article, summary="12345 " * 200)], now)
    assert fact.text is not None
    assert fact.text.endswith("12345 …")
    assert len(fact.text) < 700


def test_an_edited_article_is_a_new_fact(article: Article, now: datetime) -> None:
    [first] = news_facts("ACME", [article], now)
    [same] = news_facts("ACME", [article], now + timedelta(hours=1))
    [edited] = news_facts("ACME", [replace(article, title="Acme loses a deal")], now)
    assert first.id == same.id
    assert first.id != edited.id


def test_releases_and_focused_articles_stay_when_there_are_many(
    article: Article, now: datetime
) -> None:
    broad = [
        replace(
            article,
            id=str(n),
            title=f"Broad {n}",
            symbols=frozenset({"ACME", "A", "B"}),
            published_at=now - timedelta(hours=n),
        )
        for n in range(10)
    ]
    release = replace(broad[9], title="Release", publisher="Business Wire")
    titles = [
        str(fact.text).split("\n")[0]
        for fact in news_facts("ACME", [*broad, release, article], now)
    ]
    assert titles[:6] == [f"Paper: Broad {n}" for n in range(6)]
    assert titles[6:] == ["Business Wire: Release", "Paper: Acme wins a deal"]
