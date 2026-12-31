"""Shared helpers for creator tests. All creators and calls are synthetic."""

from datetime import datetime, timedelta

from hedgefund.db.creators import CreatorCall


def make_call(logged_at: datetime, **changes: object) -> CreatorCall:
    values: dict[str, object] = {
        "creator": "Acme Investing",
        "symbol": "ACME",
        "stance": "bullish",
        "said_on": logged_at.date() - timedelta(days=1),
        "link": "https://example.com/video",
        "entered_by": "owner",
        "logged_at": logged_at,
    }
    return CreatorCall.model_validate(values | changes)
