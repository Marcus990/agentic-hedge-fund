# ADR 0005: The monitor learns what you own, never how much

**Status:** accepted by the owner on 2027-01-01

**Context.** No agent used to see anything about a real account. So the team could find
new ideas, but could not warn the owner about a company already held.

**Decision.** One agent, the monitor, is given the symbol, the name and whether it is a
fund, for everything held in any account. `Subject` in `domain/checkups.py` is all it is
told. Amounts, costs, gains, cash and account names stay on the Mac. The portfolio
manager still sees only the first practice account.

**Consequences.** The AI provider can see which companies the owner holds. The monitor
may say that something deserves a look, but an answer that suggests buying, selling or
holding is rejected. It cannot prepare an order.
