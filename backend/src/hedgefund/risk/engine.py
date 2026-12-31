"""Runs every rule and combines the results without losing any of them."""

from collections.abc import Sequence
from dataclasses import replace

from hedgefund.risk.context import TradeContext
from hedgefund.risk.results import Outcome, RiskReport, RuleResult, worst_outcome
from hedgefund.risk.rules import DEFAULT_RULES, Rule


class RiskEngine:
    def __init__(self, rules: Sequence[Rule] = DEFAULT_RULES) -> None:
        if not rules:
            raise ValueError("an engine without rules would approve everything")
        self._rules = tuple(rules)

    def evaluate(self, trade: TradeContext) -> RiskReport:
        """Judge the trade, shrinking it as far as the rules ask.

        A smaller order can break a rule the original passed, such as the minimum
        order value, so every rule runs again after each resize. The report keeps
        the most severe result from each rule.
        """
        current = trade
        kept = self._run(current)
        latest = kept
        while worst_outcome(latest) is Outcome.RESIZE:
            quantity = min(r.max_quantity for r in latest if r.max_quantity is not None)
            if quantity >= current.quantity:
                raise ValueError("a resize must reduce the quantity")
            current = replace(current, quantity=quantity)
            latest = self._run(current)
            kept = tuple(
                old if old.outcome.severity > new.outcome.severity else new
                for old, new in zip(kept, latest, strict=True)
            )
        blocked = worst_outcome(kept) is Outcome.BLOCK
        return RiskReport(
            requested_quantity=trade.quantity,
            approved_quantity=0 if blocked else current.quantity,
            results=kept,
        )

    def _run(self, trade: TradeContext) -> tuple[RuleResult, ...]:
        return tuple(rule(trade) for rule in self._rules)
