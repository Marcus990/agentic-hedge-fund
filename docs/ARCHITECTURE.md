# Architecture

## Shape

```
outside data -> collectors -> facts (SQLite) -> screener -> analysts -> skeptic
                                                                          |
iPhone app <- API <- order ticket <- risk rules <- portfolio manager <----+
     |
     +-- Face ID approval -> paper broker -> ledger -> monitor and scoring
                          -> moomoo, only for a real account with real orders on
```

## Packages

Dependencies point down this list. `domain` imports nothing else from the app.

| Package | Responsibility |
|---|---|
| `api` | HTTP interface for the app |
| `pipeline` | Runs the daily workflow and wires parts together |
| `agents` | Prompts, model access, structured output and number checks |
| `screener` | Pure functions that rank, filter and value the market |
| `risk` | Pure functions that pass, resize or block |
| `broker` | Account data and paper fills behind one interface, and the one module that can send a real order |
| `scoring` | Pure functions that compare ideas with a benchmark |
| `collectors` | One client per outside source, all producing facts |
| `db` | Connections, migrations and repositories |
| `domain` | Shared immutable types and vocabulary |

## The desks

Each agent is one desk. Stored records keep the name in the first column.

| Name in code | Desk in the app | Covers |
|---|---|---|
| `fundamentals` | Fundamental Research | Accounts, ratios, prices, interest rates, open jobs |
| `filings` | Ownership Desk | Insiders, activists, planned sales, Congress, large investors |
| `catalyst` | News & Events Desk | Company announcements, news, earnings dates |
| `regulatory` | Policy & Regulatory Desk | Government contracts, medical studies, recalls |
| `street` | Wall Street Desk | Analysts' ratings, price targets and profit forecasts |
| `technical` | Technical Analysis Desk | Price trends, indicators, large orders |
| `trend_scout` | Alternative Data Desk | App charts, games, page views |
| `creator_crowd` | Sentiment Desk | Reddit, and calls by online creators |
| `skeptic` | Short Desk | Everything. Argues against each company, and never sells short |
| `portfolio_manager` | Portfolio Manager | The desks' finished reports |
| `position_monitor` | Portfolio Monitoring | News about what the owner holds |

The risk rules are code and not an agent, and the owner has the last word. Two desks never
read the same event, so that it is not counted twice. Only the short desk and portfolio
monitoring see everything.

## Mobile app

`mobile/` is an Expo app in strict TypeScript. It shows data and collects decisions.
It holds no rules of its own, because the Mac checks everything again.

| Folder in `mobile/src` | Responsibility |
|---|---|
| `app` | One file per screen, found by expo-router |
| `api` | One typed method per API route. Checks every answer, never retries, stores nothing |
| `session` | Pairs the phone, keeps the token in the Keychain, notices when it is revoked |
| `signing` | Checks a challenge, then signs it with the key behind Face ID |
| `features` | The parts of one screen, such as the approval flow |
| `components` | Shared building blocks, including the "Paper trading" label |
| `theme` | Colours for light and dark mode, and spacing |

`services.ts` is the only file that connects the app to the phone and the network. Tests
replace it.

`api/schema.generated.ts` holds the types and the runtime checks. After a change to
`docs/openapi.json`, run `npm run api:generate`. CI fails if the file is old.

## Key decisions

- [ADR 0001: Paper trading is enforced by the type system](adr/0001-paper-only.md)
- [ADR 0002: Live orders need the owner's signature, one at a time](adr/0002-owner-approved-live-orders.md)
- [ADR 0002: Agents exchange stored records, not chat](adr/0002-stored-records.md)
- [ADR 0003: SQLite with plain SQL migrations](adr/0003-sqlite.md)
- [ADR 0004: The approval key is in the Keychain, not the Secure Enclave](adr/0004-approval-key-on-the-phone.md)
- [How much each agent and source counts](INFLUENCE.md)
- [ADR 0005: The monitor learns what you own, never how much](adr/0005-the-monitor-knows-names.md)
