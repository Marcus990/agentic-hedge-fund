"""What this app's own orders did in a real account, worked out from the broker's list.

The owner may also trade there without this app. Their purchases are theirs, so they
are not measured here. Their sales count first against what this app bought.
"""

from collections.abc import Iterable, Mapping
from decimal import ROUND_UP
from uuid import NAMESPACE_URL, UUID, uuid5

from hedgefund.broker.fees import FeeSchedule
from hedgefund.broker.moomoo_orders import BrokerOrder
from hedgefund.clock import market_date
from hedgefund.db.orders import Fill, Position, TicketRepository, replay
from hedgefund.db.prices import Split
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot
from hedgefund.risk.context import canonical_symbol


class BrokerLedger:
    """Serves the position monitor like a paper account's own ledger does."""

    def __init__(
        self,
        orders: Iterable[BrokerOrder],
        tickets: TicketRepository,
        splits: Iterable[Split],
        fees: FeeSchedule,
    ) -> None:
        self._tickets = tickets
        self._splits = tuple(splits)
        self._fees = fees
        self._fills = self._read(orders)

    def fills(self) -> tuple[Fill, ...]:
        return self._fills

    def get_ticket(self, ticket_id: UUID) -> OrderTicket | None:
        return self._tickets.get_ticket(ticket_id)

    def bought_here(self, account: PortfolioSnapshot) -> PortfolioSnapshot | None:
        """The part of an account that this app bought. None if the two do not fit."""
        held = {canonical_symbol(holding.symbol): holding for holding in account.holdings}
        found = []
        for symbol, position in self._positions(account).items():
            holding = held.get(canonical_symbol(symbol))
            if holding is None or holding.quantity < position.quantity:
                return None
            found.append(
                holding.model_copy(
                    update={
                        "symbol": symbol,
                        "quantity": position.quantity,
                        "average_cost": position.average_cost,
                        "opened_at": position.opened_at,
                    }
                )
            )
        return account.model_copy(update={"holdings": tuple(found)})

    def _positions(self, account: PortfolioSnapshot) -> Mapping[str, Position]:
        return replay(self._fills, self._splits, through=market_date(account.as_of))

    def _read(self, orders: Iterable[BrokerOrder]) -> tuple[Fill, ...]:
        fills: list[Fill] = []
        names: dict[str, str] = {}
        for order in sorted(orders, key=lambda order: order.updated_at):
            quantity = int(order.filled_quantity.to_integral_value(ROUND_UP))
            if not quantity or order.average_price is None:
                continue
            key = canonical_symbol(order.symbol)
            ticket = None if order.ticket_id is None else self._tickets.get_ticket(order.ticket_id)
            if order.side is OrderSide.BUY:
                if ticket is None:
                    continue
                names[key] = ticket.symbol
            else:
                day = market_date(order.updated_at)
                position = replay(fills, self._splits, through=day).get(names.get(key, ""))
                if position is None:
                    continue
                quantity = min(quantity, position.quantity)
            fills.append(
                Fill(
                    ticket_id=uuid5(NAMESPACE_URL, f"moomoo-order:{order.number}")
                    if ticket is None
                    else ticket.id,
                    symbol=names[key],
                    side=order.side,
                    quantity=quantity,
                    price=order.average_price,
                    fees=self._fees.fee(quantity),
                    filled_at=order.updated_at,
                )
            )
        return tuple(fills)
