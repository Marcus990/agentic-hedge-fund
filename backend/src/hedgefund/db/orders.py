"""Storage for the tickets, fills and cash of one account."""

import sqlite3
from collections import deque
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from hedgefund.clock import market_date
from hedgefund.db.connection import transaction
from hedgefund.db.prices import PriceRepository, Split
from hedgefund.domain.base import DomainModel, Money, Price, Symbol, UtcDatetime
from hedgefund.domain.portfolio import (
    AssetKind,
    Holding,
    OrderSide,
    OrderTicket,
    PortfolioSnapshot,
)

_TICKET_COLUMNS = tuple(OrderTicket.model_fields)


class LedgerError(ValueError):
    """The ledger refused an entry, and nothing was stored."""


class ConflictingEntryError(LedgerError):
    """A stored entry has the same id but different content."""


class UnknownTicketError(LedgerError):
    """There is no stored ticket with this id."""


class InsufficientCashError(LedgerError):
    """The entry would make cash negative."""


class InsufficientSharesError(LedgerError):
    """The entry would sell more shares than are held."""


class Fill(DomainModel):
    """Shares that were bought or sold at once: a ticket's execution, or a closure."""

    ticket_id: UUID
    """For a closure, its own id. There is no ticket with it."""
    symbol: Symbol
    side: OrderSide
    quantity: Annotated[int, Field(gt=0)]
    price: Money
    fees: Money
    filled_at: UtcDatetime

    @property
    def cash_change(self) -> Decimal:
        notional = self.quantity * self.price
        return (notional if self.side is OrderSide.SELL else -notional) - self.fees


class PositionClosure(DomainModel):
    """Shares that ended without a sale. The price is zero if nothing was paid."""

    id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    quantity: Annotated[int, Field(gt=0)]
    price: Money
    closed_at: UtcDatetime
    nonce: str
    """Links to the signature that allowed it."""


class CashReason(StrEnum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    DIVIDEND = "dividend"


class CashMovement(DomainModel):
    """Cash that moved for a reason other than a trade. Withdrawals are negative."""

    id: UUID = Field(default_factory=uuid4)
    reason: CashReason
    amount: Annotated[Decimal, Field(allow_inf_nan=False)]
    occurred_at: UtcDatetime

    @model_validator(mode="after")
    def _sign_matches_reason(self) -> Self:
        if self.amount == 0 or (self.amount < 0) != (self.reason is CashReason.WITHDRAWAL):
            raise ValueError("only withdrawals are negative, and no movement is zero")
        return self


class Position(DomainModel):
    symbol: Symbol
    quantity: Annotated[int, Field(gt=0)]
    cost: Money
    """What the shares still held cost, including the fees paid to buy them."""
    opened_at: UtcDatetime

    @property
    def average_cost(self) -> Decimal:
        return self.cost / self.quantity


class Mark(DomainModel):
    """Current facts needed to value a position."""

    price: Price
    kind: AssetKind
    sector: str | None = None


def _closing_fill(closure: PositionClosure) -> Fill:
    return Fill(
        ticket_id=closure.id,
        symbol=closure.symbol,
        side=OrderSide.SELL,
        quantity=closure.quantity,
        price=closure.price,
        fees=Decimal(0),
        filled_at=closure.closed_at,
    )


def replay(fills: Iterable[Fill], splits: Iterable[Split], *, through: date) -> dict[str, Position]:
    """Rebuild open positions from fills in the order they happened.

    A split takes effect before trading on its date, for shares held by then.
    """
    positions: dict[str, Position] = {}
    waiting = deque(sorted(splits, key=lambda split: split.execution_date))
    for fill in fills:
        _apply_splits(positions, waiting, through=market_date(fill.filled_at))
        held = positions.get(fill.symbol)
        if fill.side is OrderSide.BUY:
            positions[fill.symbol] = Position(
                symbol=fill.symbol,
                quantity=(held.quantity if held else 0) + fill.quantity,
                cost=(held.cost if held else Decimal(0)) - fill.cash_change,
                opened_at=held.opened_at if held else fill.filled_at,
            )
            continue
        if held is None or fill.quantity > held.quantity:
            raise InsufficientSharesError(f"cannot sell {fill.quantity} {fill.symbol}")
        remaining = held.quantity - fill.quantity
        if remaining == 0:
            del positions[fill.symbol]
        else:
            cost = held.cost * remaining / held.quantity
            positions[fill.symbol] = held.model_copy(update={"quantity": remaining, "cost": cost})
    _apply_splits(positions, waiting, through=through)
    return positions


def _apply_splits(positions: dict[str, Position], waiting: deque[Split], *, through: date) -> None:
    """Take the splits up to a day from `waiting`. The total cost does not change.

    Part of a share is dropped. Brokers pay cash for it, which can be recorded by hand.
    """
    while waiting and waiting[0].execution_date <= through:
        split = waiting.popleft()
        held = positions.get(split.symbol)
        if held is None:
            continue
        quantity = int(held.quantity * split.split_to / split.split_from)
        if quantity == 0:
            del positions[split.symbol]
        else:
            positions[split.symbol] = held.model_copy(update={"quantity": quantity})


class WrongAccountError(LedgerError):
    """The ticket belongs to another account."""


class TicketRepository:
    """Finds a ticket of any account."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get_ticket(self, ticket_id: UUID) -> OrderTicket | None:
        row = self._connection.execute(
            "SELECT * FROM order_tickets WHERE id = ?", (str(ticket_id),)
        ).fetchone()
        return None if row is None else OrderTicket.model_validate(dict(row))


class OrderRepository(TicketRepository):
    """Apart from finding a ticket by id, everything here is about one account."""

    def __init__(self, connection: sqlite3.Connection, account_id: UUID) -> None:
        super().__init__(connection)
        self.account_id = account_id
        self._account = (str(account_id),)

    def add_ticket(self, ticket: OrderTicket) -> None:
        """Store a ticket. Storing the same one again is harmless."""
        self._require_own(ticket)
        with transaction(self._connection):
            existing = self.get_ticket(ticket.id)
            if existing is None:
                values = ticket.model_dump(mode="json")
                placeholders = ", ".join("?" for _ in _TICKET_COLUMNS)
                self._connection.execute(
                    f"INSERT INTO order_tickets ({', '.join(_TICKET_COLUMNS)}) "  # noqa: S608
                    f"VALUES ({placeholders})",
                    tuple(values[column] for column in _TICKET_COLUMNS),
                )
            elif existing != ticket:
                raise ConflictingEntryError(f"ticket {ticket.id} is already stored differently")

    def tickets_since(self, moment: datetime) -> tuple[OrderTicket, ...]:
        """Tickets created at or after `moment`, newest first."""
        rows = self._connection.execute(
            "SELECT * FROM order_tickets WHERE account_id = ? ORDER BY rowid DESC", self._account
        )
        tickets = (OrderTicket.model_validate(dict(row)) for row in rows)
        recent = [ticket for ticket in tickets if ticket.created_at >= moment]
        return tuple(sorted(recent, key=lambda ticket: ticket.created_at, reverse=True))

    def get_fill(self, ticket_id: UUID) -> Fill | None:
        return next((fill for fill in self.fills() if fill.ticket_id == ticket_id), None)

    def record_fill(
        self, ticket_id: UUID, *, price: Decimal, fees: Decimal, filled_at: datetime
    ) -> Fill:
        """Fill a whole ticket once.

        The checks and the insert share one transaction. If the ticket was already
        filled, the original fill is returned and nothing changes.
        """
        with transaction(self._connection):
            ticket = self.get_ticket(ticket_id)
            if ticket is None:
                raise UnknownTicketError(f"ticket {ticket_id} is not stored")
            self._require_own(ticket)
            fills = self.fills()
            for existing in fills:
                if existing.ticket_id == ticket_id:
                    return existing
            fill = Fill(
                ticket_id=ticket_id,
                symbol=ticket.symbol,
                side=ticket.side,
                quantity=ticket.quantity,
                price=price,
                fees=fees,
                filled_at=filled_at,
            )
            self._replay((*fills, fill), filled_at)
            self._require_cash(fill.cash_change)
            values = fill.model_dump(mode="json")
            self._connection.execute(
                "INSERT INTO fills (ticket_id, price, fees, filled_at) VALUES (?, ?, ?, ?)",
                (values["ticket_id"], values["price"], values["fees"], values["filled_at"]),
            )
        return fill

    def add_cash(self, movement: CashMovement) -> None:
        """Record a deposit, withdrawal or dividend. Repeating the same one is harmless."""
        with transaction(self._connection):
            self.insert_cash(movement)

    def insert_cash(self, movement: CashMovement) -> None:
        """The same, inside the caller's transaction."""
        row = self._connection.execute(
            "SELECT id, reason, amount, occurred_at FROM cash_movements "
            "WHERE account_id = ? AND id = ?",
            (*self._account, str(movement.id)),
        ).fetchone()
        if row is not None:
            if CashMovement.model_validate(dict(row)) != movement:
                raise ConflictingEntryError(f"cash movement {movement.id} differs")
            return
        self._require_cash(movement.amount)
        self._connection.execute(
            "INSERT INTO cash_movements (account_id, id, reason, amount, occurred_at) "
            "VALUES (:account_id, :id, :reason, :amount, :occurred_at)",
            {**movement.model_dump(mode="json"), "account_id": str(self.account_id)},
        )

    def has_cash(self, movement_id: UUID) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM cash_movements WHERE account_id = ? AND id = ?",
            (*self._account, str(movement_id)),
        ).fetchone()
        return row is not None

    def add_closure(self, closure: PositionClosure) -> None:
        """Record the end of a position. Call it inside a transaction."""
        self._replay((*self.fills(), _closing_fill(closure)), closure.closed_at)
        self._connection.execute(
            "INSERT INTO position_closures "
            "(id, account_id, symbol, quantity, price, closed_at, nonce) "
            "VALUES (:id, :account_id, :symbol, :quantity, :price, :closed_at, :nonce)",
            {**closure.model_dump(mode="json"), "account_id": str(self.account_id)},
        )

    def fills(self) -> tuple[Fill, ...]:
        """Everything that changed a position, in the order it happened."""
        rows = self._connection.execute(
            "SELECT id, symbol, quantity, price, closed_at, nonce FROM position_closures "
            "WHERE account_id = ? ORDER BY rowid",
            self._account,
        )
        closures = [_closing_fill(PositionClosure.model_validate(dict(row))) for row in rows]
        return tuple(sorted((*self._trades(), *closures), key=lambda fill: fill.filled_at))

    def _trades(self) -> tuple[Fill, ...]:
        rows = self._connection.execute(
            "SELECT ticket_id, symbol, side, quantity, price, fees, filled_at "
            "FROM fills JOIN order_tickets ON order_tickets.id = fills.ticket_id "
            "WHERE account_id = ? ORDER BY sequence",
            self._account,
        )
        return tuple(Fill.model_validate(dict(row)) for row in rows)

    def trades_since(self, since: datetime) -> tuple[Fill, ...]:
        """Executed orders at or after `since`, for the frequency rules."""
        return tuple(fill for fill in self._trades() if fill.filled_at >= since)

    def cash(self) -> Decimal:
        rows = self._connection.execute(
            "SELECT amount FROM cash_movements WHERE account_id = ?", self._account
        )
        moved = sum((Decimal(row["amount"]) for row in rows), Decimal(0))
        return moved + sum((fill.cash_change for fill in self.fills()), Decimal(0))

    def positions(self, as_of: datetime) -> dict[str, Position]:
        """What is held, with every split known by then applied."""
        return self._replay(self.fills(), as_of)

    def snapshot(
        self, *, as_of: datetime, marks: Mapping[str, Mark], held_at: datetime | None = None
    ) -> PortfolioSnapshot:
        """Value the account. Every open position needs a mark.

        `held_at` says when the shares are counted, if the prices are from earlier.
        """
        with transaction(self._connection):  # cash and positions from the same moment
            positions, cash = self.positions(held_at or as_of), self.cash()
        missing = sorted(positions.keys() - marks.keys())
        if missing:
            raise ValueError(f"no market data for {', '.join(missing)}")
        return PortfolioSnapshot(
            as_of=as_of,
            cash=cash,
            holdings=tuple(
                Holding(
                    symbol=symbol,
                    kind=marks[symbol].kind,
                    quantity=Decimal(position.quantity),
                    average_cost=position.average_cost,
                    market_price=marks[symbol].price,
                    sector=marks[symbol].sector,
                    opened_at=position.opened_at,
                )
                for symbol, position in sorted(positions.items())
            ),
        )

    def _replay(self, fills: Iterable[Fill], as_of: datetime) -> dict[str, Position]:
        splits = PriceRepository(self._connection).splits()
        return replay(fills, splits, through=market_date(as_of))

    def _require_own(self, ticket: OrderTicket) -> None:
        if ticket.account_id != self.account_id:
            raise WrongAccountError(f"ticket {ticket.id} belongs to another account")

    def _require_cash(self, change: Decimal) -> None:
        available = self.cash()
        if available + change < 0:
            raise InsufficientCashError(f"US${-change:,.2f} needed, US${available:,.2f} available")
