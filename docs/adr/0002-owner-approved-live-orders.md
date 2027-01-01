# ADR 0002: Live orders need the owner's signature, one at a time

**Status:** accepted. Replaces [ADR 0001](0001-paper-only.md) for live accounts.
Paper accounts keep working as before.

**Context.** The owner wants practice accounts and a real TFSA side by side, and
wants to place real orders from the app. ADR 0001 ruled that out and asked for a
new decision record before it changed. The plan put live orders after eight weeks
of paper trading. The owner chose to build them now, next to paper trading.

**Decision.**

1. **An account is paper or live for good.** Every order belongs to one account.
   Its mode and account are part of the digest that the phone signs, so an
   approval for a paper order can never fit a live one.
2. **Only a signature sends a live order.** Each one needs its own Face ID
   approval of the exact symbol, side, quantity, limit price and account. There
   are no standing approvals. Agents, scheduled runs and the command line cannot
   approve.
3. **Live trading starts off.** Connecting moomoo allows reading only. Turning
   live orders on for an account is a separate signed action. Turning them off
   needs no signature, and neither does the kill switch.
4. **Only plain orders.** Whole shares, limit price, good for the day, regular
   hours, US stocks and ETFs, buying with cash that is there or selling shares
   that are held. No market orders, margin, short sales or options.
5. **Live accounts have their own caps.** A largest order value and a largest
   total per day apply on top of the normal risk rules. Raising one needs a
   signature. A missing cap blocks the order.
6. **Never send twice.** The intent to send is stored first. moomoo ignores a
   repeated request id for only ten minutes, so an order with an unknown outcome
   is looked up by its own tag and is never sent again automatically. If it cannot
   be found, the owner is told to check moomoo.
7. **The broker is the truth.** Cash, holdings and fills of a live account are
   read from moomoo. They are never assumed from our own ledger.
8. **Questions from the broker stop the order.** If moomoo asks for an extra
   confirmation, the order is refused and its question is shown. The app never
   confirms on the owner's behalf.
9. **Credentials stay on the owner's computer,** outside the repository, the
   database and the logs. Agents never receive them.

**Still unconfirmed.** moomoo's documentation does not mention TFSAs. Whether its
cloud API offers the account, and permits orders in it from an owner's own app, is
known only once the owner connects and moomoo answers.

**Consequences.** Paper results no longer gate live trading; the caps limit what a
mistake can cost instead. Tests use a fake broker and never reach a real one. The
owner places the first live order.
