"""Matches company names, because public records rarely give a stock symbol.

A missed record costs less than one about another company, so an unclear match is no match.
"""

import re


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_LEGAL = _words(
    "and & inc incorporated corp corporation co company companies ltd limited llc llp lp plc "
    "nv sa ag se ab asa spa holding holdings group trust the com cl class a adr ads"
)
"""Words that say how a company is set up, and not which one it is."""
_DECORATION = re.compile(r"/[a-z]{2,3}/?$|\.com\b|['\u2019.](?=\w)")
"""The SEC ends some names with a state, as in `Bank of America Corp /DE/`."""
_BRANCHES = _words(
    "usa us america american americas north international global worldwide operations services "
    "technologies technology systems federal government solutions sales distribution "
    "manufacturing mfg products research development web"
)
"""Words that a company adds for a branch of its own."""


def brand(name: str) -> tuple[str, ...]:
    """The words that set a company apart: `Rocket Lab Corp.` is `rocket lab`."""
    plain = _DECORATION.sub("", name.lower())
    words = re.sub(r"[^a-z0-9& ]+", " ", plain).split()
    while words and words[0] in _LEGAL:
        words.pop(0)
    while len(words) > 1 and words[-1] in _LEGAL:
        words.pop()
    return tuple(words)


def is_same_company(name: str, recorded: str) -> bool:
    """Whether a record names this company or a branch of it.

    A name of one word, such as Target, begins many other names. Then only words that are
    usual for a branch may follow it.
    """
    wanted, found = brand(name), brand(recorded)
    if not wanted or found[: len(wanted)] != wanted:
        return False
    rest = set(found[len(wanted) :]) - _LEGAL
    return len(wanted) > 1 or rest <= _BRANCHES
