# ADR 0003: SQLite with plain SQL migrations

**Status:** accepted

**Context.** One person runs the system on one computer, and may later want a
hosted version.

**Decision.** Use SQLite in WAL mode, small repository classes and numbered SQL
files. Checksums detect a migration that was edited after it was applied.

**Consequences.** There is no server to run. SQL stays inside repositories, so
moving to another database would not affect rules, agents or the API.
