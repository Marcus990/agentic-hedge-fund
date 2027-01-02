"""How often Reddit's stock forums mention a share, as counted by ApeWisdom.

Only numbers are read. What people write there never reaches an agent.
"""

from datetime import datetime
from functools import cached_property
from typing import Annotated

from pydantic import BaseModel, Field, TypeAdapter

from hedgefund.collectors.http import SourceClient
from hedgefund.collectors.records.base import Record, RecordFormatError, read
from hedgefund.domain.checkups import Subject

URL = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/{page}"
_MOST_PAGES = 15


class _Row(BaseModel):
    ticker: str
    rank: int
    mentions: int
    upvotes: int
    rank_before: int | None = Field(None, alias="rank_24h_ago")
    mentions_before: int | None = Field(None, alias="mentions_24h_ago")


class _Page(BaseModel):
    pages: Annotated[int, Field(ge=1)]
    results: list[_Row]


_PAGE = TypeAdapter(_Page)


class RedditMentions:
    name = "reddit"

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        row = self._rows.get(company.symbol)
        if row is None:
            return ()
        before = (
            f"{row.mentions_before} the day before"
            if row.mentions_before
            else "none that were counted the day before"
        )
        return (
            Record(
                kind="mentions",
                text=(
                    f"Mentions of {company.symbol} in Reddit's stock forums within a day: "
                    f"{row.mentions}, against {before}. Upvotes: {row.upvotes}. "
                    f"Rank by mentions: {row.rank} of {len(self._rows)} shares"
                ),
                published_on=now.date(),
                url=f"https://apewisdom.io/stocks/{company.symbol}/",
            ),
        )

    @cached_property
    def _rows(self) -> dict[str, _Row]:
        """Read once for each run, because the list covers every share."""
        first = self._page(1)
        if first.pages > _MOST_PAGES:
            raise RecordFormatError("the list of Reddit mentions is far too long")
        rest = (self._page(number) for number in range(2, first.pages + 1))
        return {row.ticker: row for page in (first, *rest) for row in page.results}

    def _page(self, number: int) -> _Page:
        return read(_PAGE, self._client.get(URL.format(page=number)))
