"""Checks agent records against stored facts.

These functions only report problems. A record with any problem must be blocked,
never corrected, because a silent fix would hide an unreliable agent.
"""

from collections.abc import Iterable, Mapping
from datetime import datetime

from hedgefund.agents.numbers import is_exact, known_fact_dates, unsupported
from hedgefund.domain.checkups import Checkup
from hedgefund.domain.research import Evidence, Fact, Pitch, Scorecard, SkepticMemo

Facts = Mapping[str, Fact]

NEUTRAL_SCORE = 3
_FEWEST_WORDS = 3
"""A main text shorter than this is filler, such as "placeholder" or "N/A"."""


def verify_scorecard(scorecard: Scorecard, facts: Facts, cutoff: datetime) -> tuple[str, ...]:
    prose = (scorecard.summary, *scorecard.warnings, *scorecard.unknowns)
    problems = list(_check_substance("summary", scorecard.summary))
    if scorecard.score != NEUTRAL_SCORE and not scorecard.evidence:
        problems.append(f"a score of {scorecard.score} needs evidence")
    return (*problems, *_verify(scorecard.symbol, scorecard.evidence, prose, facts, cutoff))


def verify_memo(memo: SkepticMemo, facts: Facts, cutoff: datetime) -> tuple[str, ...]:
    prose = (memo.headline or "", memo.strongest_case, *memo.missing_evidence, *memo.kill_criteria)
    return (
        *_check_substance("strongest_case", memo.strongest_case),
        *_verify(memo.symbol, memo.evidence, prose, facts, cutoff),
    )


def verify_checkup(checkup: Checkup, facts: Facts, cutoff: datetime) -> tuple[str, ...]:
    prose = (checkup.headline, checkup.summary, *checkup.watch_for)
    return (
        *_check_substance("summary", checkup.summary),
        *_verify(checkup.symbol, checkup.evidence, prose, facts, cutoff),
    )


def verify_pitch(pitch: Pitch, facts: Facts, cutoff: datetime) -> tuple[str, ...]:
    prose = (
        pitch.business,
        pitch.variant_view,
        pitch.bear_case,
        pitch.response_to_skeptic,
        *pitch.kill_criteria,
        *pitch.unknowns,
        *(catalyst.description for catalyst in pitch.catalysts),
    )
    problems = [
        *_check_substance("variant_view", pitch.variant_view),
        *_check_substance("response_to_skeptic", pitch.response_to_skeptic),
        *_verify(pitch.symbol, pitch.evidence, prose, facts, cutoff),
    ]
    cited = _cited(pitch.evidence, facts)
    known_dates = known_fact_dates(cited)
    problems += [
        f"no cited fact supports the catalyst date {catalyst.expected_on}"
        for catalyst in pitch.catalysts
        if catalyst.expected_on is not None and catalyst.expected_on not in known_dates
    ]
    if pitch.valuation is not None:
        values = (pitch.valuation.bear, pitch.valuation.base, pitch.valuation.bull)
        problems += [
            f"no cited fact supports the valuation {value}"
            for value in values
            if not any(is_exact(value, fact) for fact in cited)
        ]
        problems += _check_prose((pitch.valuation.method,), cited)
    return tuple(problems)


def _verify(
    symbol: str,
    evidence: tuple[Evidence, ...],
    prose: Iterable[str],
    facts: Facts,
    cutoff: datetime,
) -> tuple[str, ...]:
    problems: list[str] = []
    for item in evidence:
        for fact_id in item.fact_ids:
            problems += _check_fact(fact_id, facts.get(fact_id), symbol, cutoff)
        problems += [
            f"{number.value} does not match fact {number.fact_id!r}"
            for number in item.numbers
            if (fact := facts.get(number.fact_id)) is not None and not is_exact(number.value, fact)
        ]
        # A statement must stand on its own citations, not on another item's.
        problems += _check_prose((item.statement,), _cited((item,), facts))
    problems += _check_prose(prose, _cited(evidence, facts))
    return tuple(problems)


def _check_substance(field: str, text: str) -> tuple[str, ...]:
    if len(text.split()) >= _FEWEST_WORDS:
        return ()
    return (f"{field} says nothing: {text!r}",)


def _check_fact(fact_id: str, fact: Fact | None, symbol: str, cutoff: datetime) -> list[str]:
    if fact is None:
        return [f"fact {fact_id!r} does not exist"]
    problems = []
    if fact.symbol not in {None, symbol}:
        problems.append(f"fact {fact_id!r} is about {fact.symbol}, not {symbol}")
    if max(fact.published_at, fact.retrieved_at) > cutoff:
        problems.append(f"fact {fact_id!r} was not known by the cutoff")
    return problems


def _check_prose(texts: Iterable[str], cited: tuple[Fact, ...]) -> list[str]:
    return [
        f"no cited fact supports {number!r} in {text!r}"
        for text in texts
        for number in unsupported(text, cited)
    ]


def _cited(evidence: Iterable[Evidence], facts: Facts) -> tuple[Fact, ...]:
    ids = dict.fromkeys(fact_id for item in evidence for fact_id in item.fact_ids)
    return tuple(facts[fact_id] for fact_id in ids if fact_id in facts)
