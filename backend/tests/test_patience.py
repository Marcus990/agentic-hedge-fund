import pytest
from pydantic import BaseModel

from hedgefund.agents.fake import FakeLanguageModel, Reply
from hedgefund.agents.model import ModelTimeoutError, ModelUnavailableError, RateLimitedError
from hedgefund.agents.patience import PatientModel


class Answer(BaseModel):
    text: str


def ask(waits: list[float], *replies: Reply, attempts: int = 4) -> str:
    model = PatientModel(FakeLanguageModel(replies), attempts=attempts, sleep=waits.append)
    return model.generate(purpose="test", system="", data={}, output_type=Answer).output.text


def test_waits_as_long_as_asked_then_continues() -> None:
    waits: list[float] = []
    limits = (RateLimitedError("7"), RateLimitedError("9000"), RateLimitedError(None))
    assert ask(waits, *limits, {"text": "done"}) == "done"
    assert waits == [7, 120, 80]


def test_gives_up_after_the_last_attempt() -> None:
    waits: list[float] = []
    with pytest.raises(RateLimitedError):
        ask(waits, RateLimitedError(None), RateLimitedError(None), attempts=2)
    assert waits == [20]


def test_tries_again_after_an_outage() -> None:
    waits: list[float] = []
    outage = ModelUnavailableError("HTTP 503")
    assert ask(waits, outage, outage, {"text": "done"}) == "done"
    assert waits == [20, 40]


def test_other_failures_are_not_repeated() -> None:
    waits: list[float] = []
    with pytest.raises(ModelTimeoutError):
        ask(waits, ModelTimeoutError("slow"), {"text": "never asked"})
    assert waits == []


def test_needs_at_least_one_attempt() -> None:
    with pytest.raises(ValueError, match="attempts"):
        PatientModel(FakeLanguageModel(), attempts=0)
