# Architecture

## Shape

```
outside data -> collectors -> facts (SQLite) -> screener -> analysts -> skeptic
                                                                          |
iPhone app <- API <- order ticket <- risk rules <- portfolio manager <----+
     |
     +-- Face ID approval -> paper broker -> ledger -> monitor and scoring
```

## Packages

Dependencies point down this list. `domain` imports nothing else from the app.

| Package | Responsibility |
|---|---|
| `api` | HTTP interface for the app |
| `pipeline` | Runs the daily workflow and wires parts together |
| `agents` | Prompts, model access, structured output and number checks |
| `screener` | Pure functions that rank and filter the market |
| `risk` | Pure functions that pass, resize or block |
| `broker` | Account data and paper fills behind one interface |
| `scoring` | Pure functions that compare ideas with a benchmark |
| `collectors` | One client per outside source, all producing facts |
| `db` | Connections, migrations and repositories |
| `domain` | Shared immutable types and vocabulary |

## Key decisions

- [ADR 0001: Paper trading is enforced by the type system](adr/0001-paper-only.md)
- [ADR 0002: Agents exchange stored records, not chat](adr/0002-stored-records.md)
- [ADR 0003: SQLite with plain SQL migrations](adr/0003-sqlite.md)
