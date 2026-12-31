"""Reads insider trades from Form 4 and keeps only deliberate open-market purchases."""

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, ParseError

from defusedxml.ElementTree import fromstring

from hedgefund.collectors.sec.client import SecClient, SecFormatError
from hedgefund.collectors.sec.events import document_url
from hedgefund.db.filings import (
    Filing,
    InsiderOwner,
    InsiderPurchase,
    InsiderReport,
    InsiderReportRepository,
)
from hedgefund.domain.research import Fact

_log = logging.getLogger(__name__)

_FORMS = frozenset({"4", "4/A"})
_OPEN_MARKET_PURCHASE = "P"
_DOCUMENT_TYPE = re.compile(r"<TYPE>([^\r\n<]+)")
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:Z|[+-]\d{2}:\d{2})?")
_TRADING_PLAN = re.compile(r"10b5\W{0,3}1", re.IGNORECASE)
_FLAGS = {"0": False, "false": False, "1": True, "true": True}


@dataclass(frozen=True)
class ParsedForm4:
    report: InsiderReport
    incomplete_purchases: int
    """Purchases left out because the share count or price was missing or zero."""


class InsiderTradeReader:
    """Stores each report. Facts come later, from clusters, since lone buys say little."""

    def __init__(self, reports: InsiderReportRepository) -> None:
        self._reports = reports

    def __call__(
        self,
        client: SecClient,
        filing: Filing,
        retrieved_at: datetime,  # noqa: ARG002
    ) -> tuple[Fact, ...]:
        parsed = parse_form4(client.get_text(document_url(filing)), filing)
        if parsed.incomplete_purchases:
            _log.warning(
                "left out %d purchases without shares or price in %s",
                parsed.incomplete_purchases,
                filing.accession_number,
            )
        # A followed company can also be the insider, for example as a large shareholder.
        if parsed.report.issuer_cik == filing.cik:
            self._reports.add(parsed.report)
        return ()


def parse_form4(document: str, filing: Filing) -> ParsedForm4:
    """Parse the full text submission of a Form 4 or 4/A.

    Document type declarations are refused outright. Real forms have none, and they are
    how a small file can expand to fill memory or read local files.
    """
    try:
        return _parse(fromstring(_ownership_xml(document), forbid_dtd=True), filing)
    except SecFormatError:
        raise
    except (ParseError, InvalidOperation, ValueError) as error:
        reason = type(error).__name__
        raise SecFormatError(
            f"{filing.accession_number} is not a valid Form 4: {reason}"
        ) from error


def _ownership_xml(document: str) -> str:
    """Find the form among the submission's documents, which can include exhibits."""
    for part in document.split("<DOCUMENT>")[1:]:
        kind = _DOCUMENT_TYPE.search(part)
        if kind and kind[1].strip() in _FORMS:
            xml, end, _ = part.partition("<XML>")[2].partition("</XML>")
            if end:
                return xml.strip()
    raise SecFormatError("a Form 4 submission has no ownership document")


def _parse(root: Element, filing: Filing) -> ParsedForm4:
    form = _required(root, "documentType")
    if form not in _FORMS:
        raise SecFormatError(f"{filing.accession_number} is not a Form 4")
    original = _text(root, "dateOfOriginalSubmission")
    candidates = list(_open_market_purchases(root))
    purchases = tuple(purchase for purchase in candidates if purchase is not None)
    if any(purchase.traded_on > filing.filed_on for purchase in purchases):
        raise SecFormatError(f"{filing.accession_number} reports a trade after it was filed")
    report = InsiderReport(
        accession_number=filing.accession_number,
        issuer_cik=int(_required(root, "issuer/issuerCik")),
        filed_on=filing.filed_on,
        public_on=filing.public_on,
        period_of_report=_date(_required(root, "periodOfReport")),
        is_amendment=form == "4/A",
        amends_filed_on=None if original is None else _date(original),
        owners=tuple(_owner(node) for node in root.findall("reportingOwner")),
        purchases=purchases,
    )
    return ParsedForm4(report, len(candidates) - len(purchases))


def _owner(node: Element) -> InsiderOwner:
    relation = "reportingOwnerRelationship"
    roles = []
    if _flag(node, f"{relation}/isDirector"):
        roles.append("director")
    if _flag(node, f"{relation}/isOfficer"):
        roles.append(_text(node, f"{relation}/officerTitle") or "officer")
    if _flag(node, f"{relation}/isTenPercentOwner"):
        roles.append("10% owner")
    if _flag(node, f"{relation}/isOther"):
        roles.append(_text(node, f"{relation}/otherText") or "other")
    return InsiderOwner(
        cik=int(_required(node, "reportingOwnerId/rptOwnerCik")),
        name=_required(node, "reportingOwnerId/rptOwnerName"),
        roles=tuple(roles),
    )


def _open_market_purchases(root: Element) -> Iterator[InsiderPurchase | None]:
    """Yield each qualifying purchase, or None for one without a usable size or price.

    Grants, option exercises and other compensation have their own codes, and derivatives
    sit in a separate table. Trades under a 10b5-1 plan were decided long before, so they
    say nothing about what the insider thinks now.
    """
    plan_notes = {
        note.get("id")
        for note in root.findall("footnotes/footnote")
        if _TRADING_PLAN.search("".join(note.itertext()))
    }
    if (
        _flag(root, "aff10b5One")
        or _TRADING_PLAN.search(_text(root, "remarks") or "")
        # A plan note that no line refers to might be about any of them.
        or plan_notes - _note_ids(root)
    ):
        return
    for node in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        if (
            _text(node, "transactionCoding/transactionCode") != _OPEN_MARKET_PURCHASE
            or _flag(node, "transactionCoding/equitySwapInvolved")
            or _value(node, "transactionAmounts/transactionAcquiredDisposedCode") != "A"
            or plan_notes & _note_ids(node)
        ):
            continue
        shares = Decimal(_value(node, "transactionAmounts/transactionShares") or 0)
        price = Decimal(_value(node, "transactionAmounts/transactionPricePerShare") or 0)
        if shares == 0 or price == 0:
            yield None
            continue
        yield InsiderPurchase(
            traded_on=_date(_required(node, "transactionDate/value")),
            shares=shares,
            price=price,
            indirect=_value(node, "ownershipNature/directOrIndirectOwnership") != "D",
        )


def _note_ids(node: Element) -> set[str | None]:
    return {reference.get("id") for reference in node.iter("footnoteId")}


def _text(node: Element, path: str) -> str | None:
    return (node.findtext(path) or "").strip() or None


def _value(node: Element, path: str) -> str | None:
    return _text(node, f"{path}/value")


def _required(node: Element, path: str) -> str:
    text = _text(node, path)
    if text is None:
        raise SecFormatError(f"a Form 4 has no {path}")
    return text


def _flag(node: Element, path: str) -> bool:
    """Read a checkbox. Leaving it out means it was not ticked."""
    text = (_text(node, path) or "0").lower()
    if text not in _FLAGS:
        raise SecFormatError(f"a Form 4 has an unexpected value for {path}")
    return _FLAGS[text]


def _date(text: str) -> date:
    """Dates may carry a time zone, which does not change the day."""
    match = _DATE.fullmatch(text)
    if match is None:
        raise SecFormatError("a Form 4 has a malformed date")
    return date.fromisoformat(match[1])
