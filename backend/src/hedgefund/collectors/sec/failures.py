"""Tells one bad SEC page apart from the SEC being down or blocking us."""

from http import HTTPStatus

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecFormatError

_BLOCKED = frozenset({HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS})
_OUTAGE_AFTER = 3


class PageFailures:
    """Use one for each pass over many pages, and report every page to it.

    A page that keeps failing must not hold up the others forever. But the SEC blocks
    clients that keep sending requests, so a block or a run of failures stops the pass.
    """

    def __init__(self) -> None:
        self._in_a_row = 0

    def page_was_read(self) -> None:
        self._in_a_row = 0

    def skip_or_raise(
        self, error: SecFormatError | SourceError, *, failed_before: bool = False
    ) -> None:
        """Return if the pass may go on without this page, or raise its error.

        `failed_before` marks a page known to be bad, which says nothing about the SEC.
        """
        if isinstance(error, SecFormatError) or error.status == HTTPStatus.NOT_FOUND:
            self._in_a_row = 0  # The SEC did answer.
            return
        if error.status in _BLOCKED:
            raise error
        if not failed_before:
            self._in_a_row += 1
            if self._in_a_row >= _OUTAGE_AFTER:
                raise error
