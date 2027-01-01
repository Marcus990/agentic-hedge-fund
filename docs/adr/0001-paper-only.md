# ADR 0001: Paper trading is enforced by the type system

**Status:** replaced by [ADR 0002](0002-owner-approved-live-orders.md) for live
accounts. Until live accounts are built, the code still enforces this record.

**Context.** The MVP must not be able to trade real money by accident, through a
bad setting or because an agent asks for it.

**Decision.** `OrderTicket.mode` accepts only `"paper"`. The moomoo integration is
read-only and never unlocks trading.

**Consequences.** Live trading needs a visible code change, a review and a new
decision record. A configuration mistake cannot enable it.
