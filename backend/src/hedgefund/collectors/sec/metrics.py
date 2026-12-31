"""Which XBRL tags stand for each standard metric.

Companies pick their own tags and change them over time, so each metric lists
alternatives, best first. An alternative with several tags is their sum, and only
counts when every one of them was reported for the same period.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class Metric(StrEnum):
    REVENUE = "revenue"
    GROSS_PROFIT = "gross_profit"
    OPERATING_INCOME = "operating_income"
    NET_INCOME = "net_income"
    OPERATING_CASH_FLOW = "operating_cash_flow"
    CAPITAL_SPENDING = "capital_spending"
    ASSETS = "assets"
    EQUITY = "equity"
    DEBT = "debt"
    CASH = "cash"
    DILUTED_SHARES = "diluted_shares"


class Measure(StrEnum):
    FLOW = "trailing twelve months"
    """Adds up over time, such as revenue."""
    BALANCE = "balance"
    """True on one day, such as cash."""
    AVERAGE = "period average"
    """Covers a period but must never be added across periods, such as average shares."""


@dataclass(frozen=True)
class MetricRule:
    measure: Measure
    alternatives: tuple[tuple[str, ...], ...]
    unit: str = "USD"


METRIC_RULES: Mapping[Metric, MetricRule] = {
    Metric.REVENUE: MetricRule(
        Measure.FLOW,
        (
            ("Revenues",),
            ("RevenueFromContractWithCustomerExcludingAssessedTax",),
            ("RevenuesNetOfInterestExpense",),
            ("SalesRevenueNet",),
            ("RevenueFromContractWithCustomerIncludingAssessedTax",),
        ),
    ),
    Metric.GROSS_PROFIT: MetricRule(Measure.FLOW, (("GrossProfit",),)),
    Metric.OPERATING_INCOME: MetricRule(Measure.FLOW, (("OperatingIncomeLoss",),)),
    Metric.NET_INCOME: MetricRule(Measure.FLOW, (("NetIncomeLoss",), ("ProfitLoss",))),
    Metric.OPERATING_CASH_FLOW: MetricRule(
        Measure.FLOW,
        (
            ("NetCashProvidedByUsedInOperatingActivities",),
            ("NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",),
        ),
    ),
    Metric.CAPITAL_SPENDING: MetricRule(
        Measure.FLOW,
        (
            ("PaymentsToAcquirePropertyPlantAndEquipment",),
            ("PaymentsToAcquireProductiveAssets",),
        ),
    ),
    Metric.ASSETS: MetricRule(Measure.BALANCE, (("Assets",),)),
    Metric.EQUITY: MetricRule(
        Measure.BALANCE,
        (
            ("StockholdersEquity",),
            ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",),
        ),
    ),
    # Long-term debt without its current portion is never enough on its own, because it
    # would understate what the company owes.
    Metric.DEBT: MetricRule(
        Measure.BALANCE,
        (
            ("DebtLongtermAndShorttermCombinedAmount",),
            ("LongTermDebtNoncurrent", "DebtCurrent"),
            ("LongTermDebtNoncurrent", "LongTermDebtCurrent", "ShortTermBorrowings"),
            ("LongTermDebtNoncurrent", "LongTermDebtCurrent", "CommercialPaper"),
            ("LongTermDebt", "ShortTermBorrowings"),
            ("LongTermDebt", "CommercialPaper"),
            ("LongTermDebtNoncurrent", "LongTermDebtCurrent"),
            ("LongTermDebt",),
        ),
    ),
    Metric.CASH: MetricRule(
        Measure.BALANCE,
        (
            ("CashAndCashEquivalentsAtCarryingValue",),
            ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",),
        ),
    ),
    Metric.DILUTED_SHARES: MetricRule(
        Measure.AVERAGE,
        (
            ("WeightedAverageNumberOfDilutedSharesOutstanding",),
            ("WeightedAverageNumberOfShareOutstandingBasicAndDiluted",),
        ),
        unit="shares",
    ),
}
