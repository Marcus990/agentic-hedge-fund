import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.collectors.sec.failures import PageFailures


def failure(status: int | None) -> SourceError:
    return SourceError(httpx.URL("https://www.sec.gov/page"), "failed", status)


@pytest.mark.parametrize("status", [403, 429])
def test_a_block_stops_at_once(status: int) -> None:
    with pytest.raises(SourceError):
        PageFailures().skip_or_raise(failure(status), failed_before=True)


@pytest.mark.parametrize("status", [500, 503, None])
def test_the_third_failure_in_a_row_is_an_outage(status: int | None) -> None:
    failures = PageFailures()
    failures.skip_or_raise(failure(status))
    failures.skip_or_raise(failure(status))
    with pytest.raises(SourceError):
        failures.skip_or_raise(failure(status))


@pytest.mark.parametrize("answer", [None, failure(404), SecFormatError("odd")])
def test_any_answer_from_the_sec_starts_the_count_again(
    answer: SourceError | SecFormatError | None,
) -> None:
    failures = PageFailures()
    for _ in range(4):
        failures.skip_or_raise(failure(500))
        failures.skip_or_raise(failure(500))
        if answer is None:
            failures.page_was_read()
        else:
            failures.skip_or_raise(answer)


def test_pages_known_to_be_bad_are_not_an_outage() -> None:
    failures = PageFailures()
    for _ in range(10):
        failures.skip_or_raise(failure(500), failed_before=True)
