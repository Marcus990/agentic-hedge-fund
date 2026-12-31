# ADR 0002: Agents exchange stored records, not chat

**Status:** accepted

**Context.** Agents that share a model can repeat each other's mistakes, and models
sometimes invent numbers.

**Decision.** Analysts work without seeing each other's views and return validated
records. Every number cites a stored fact, and code rejects any mismatch.

**Consequences.** Each decision can be replayed and audited. Agents cannot hold a
free-form debate, which the research did not support anyway.
