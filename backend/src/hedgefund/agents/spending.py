"""Stops model spending before it goes over budget."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType

from hedgefund.agents.model import BudgetExceededError, UnknownPriceError
from hedgefund.clock import Clock
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.domain.spending import BudgetWindow, ModelCall, TokenUsage

_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPrice:
    """US dollars per million tokens. Cache writes use the 5-minute rate."""

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal

    def cost(self, usage: TokenUsage) -> Decimal:
        return (
            usage.input * self.input
            + usage.cache_write * self.cache_write
            + usage.cache_read * self.cache_read
            + usage.output * self.output
        ) / _MILLION


@dataclass(frozen=True)
class PriceTable:
    source: str
    checked_on: date
    prices: Mapping[str, ModelPrice]

    def price(self, model: str) -> ModelPrice:
        try:
            return self.prices[model]
        except KeyError:
            raise UnknownPriceError(
                f"no price for {model!r} in the table checked on {self.checked_on}"
            ) from None


ANTHROPIC_PRICES = PriceTable(
    source="https://platform.claude.com/docs/en/about-claude/pricing",
    checked_on=date(2026, 12, 31),
    prices=MappingProxyType(
        {
            "claude-sonnet-5-6": ModelPrice(
                input=Decimal(2),
                cache_write=Decimal("2.50"),
                cache_read=Decimal("0.10"),
                output=Decimal(10),
            ),
            "claude-opus-5-6": ModelPrice(
                input=Decimal(4),
                cache_write=Decimal(5),
                cache_read=Decimal("0.20"),
                output=Decimal(20),
            ),
        }
    ),
)


NO_CHARGE = ModelPrice(*[Decimal(0)] * 4)
"""For answers that a subscription already covers."""


class SpendingGuard:
    """Reserves the most a call could cost, then settles what it did cost.

    Days and months follow UTC.
    """

    def __init__(
        self,
        calls: ModelCallRepository,
        clock: Clock,
        *,
        daily_limit_usd: Decimal,
        monthly_limit_usd: Decimal,
        prices: PriceTable = ANTHROPIC_PRICES,
    ) -> None:
        self._calls = calls
        self._clock = clock
        self._daily_limit = daily_limit_usd
        self._monthly_limit = monthly_limit_usd
        self._prices = prices

    def reserve(
        self, *, model: str, purpose: str, max_input_tokens: int, max_output_tokens: int
    ) -> ModelCall:
        """Record a call before it is sent, or raise if a budget cannot cover it."""
        now = self._clock.now()
        # A cache write is the most expensive way to be billed for input.
        worst_case = TokenUsage(cache_write=max_input_tokens, output=max_output_tokens)
        call = ModelCall(
            model=model,
            purpose=purpose,
            created_at=now,
            usage=worst_case,
            cost_usd=self._prices.price(model).cost(worst_case),
        )
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        exceeded = self._calls.add_within(
            call,
            (
                BudgetWindow(name="daily", since=today, limit_usd=self._daily_limit),
                BudgetWindow(
                    name="monthly", since=today.replace(day=1), limit_usd=self._monthly_limit
                ),
            ),
        )
        if exceeded is not None:
            raise BudgetExceededError(
                f"a call costing up to ${call.cost_usd} could pass the {exceeded.name} "
                f"budget of ${exceeded.limit_usd}"
            )
        return call

    def settle(self, call: ModelCall, usage: TokenUsage) -> None:
        """Record the usage the provider reported. Use zero usage if nothing was billed."""
        self._calls.settle(
            call.model_copy(
                update={
                    "settled_at": self._clock.now(),
                    "usage": usage,
                    "cost_usd": self._prices.price(call.model).cost(usage),
                }
            )
        )
