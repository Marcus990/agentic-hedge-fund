# Contributing

## Workflow

1. Branch from `main`: `feat/…`, `fix/…`, `docs/…`, `test/…` or `chore/…`.
2. Keep each pull request to one reviewable change, ideally under 500 lines
   excluding lockfiles and fixtures.
3. Use [Conventional Commits](https://www.conventionalcommits.org/).
4. CI must pass and the change must be reviewed before it is merged. Merges keep
   individual commits, so make each one complete and well described.
5. Never push directly to `main`, and never rewrite shared history.

## Engineering principles

- **General solutions.** Fix the cause in the right layer. Do not special-case a
  ticker, a date or one test input.
- **Depend on interfaces.** Outside services sit behind a `Protocol`, so they can
  be replaced or faked. Wire concrete classes together only at the entry points.
- **Pure core, thin edges.** Rules and calculations are pure functions. Network,
  clock and database access live at the edges and are passed in.
- **One owner per concept.** Shared types live in `hedgefund.domain`. Extend
  them there; never copy them.
- **Fail closed.** Missing, stale or ambiguous data blocks an idea.
- **Exact values.** Money, prices and weights use `Decimal`. Times are UTC-aware.
- **No silent failures.** Catch specific errors, and log or surface them.

## Testing

- New behavior ships with tests, including failure paths and boundaries.
- Tests never use the network, real credentials or the real clock. Use recorded
  or synthetic fixtures and `httpx.MockTransport`.
- Prefer checking behavior through public interfaces over mocking internals.

Run what CI runs:

```bash
cd backend
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```

For the iPhone app, with the Node version in `mobile/.nvmrc`:

```bash
cd mobile
npm ci && npm run check
```

## Safety rules that reviews must enforce

- A live order needs the owner's signature on that exact order and account, and
  every other rule in [ADR 0002](docs/adr/0002-owner-approved-live-orders.md).
- Tests and development never reach a real broker.
- Agents never receive credentials, order access or the ability to change limits.
- Text from outside sources is untrusted data, never instructions.
- Secrets, personal account data and licensed market data are never committed.

## Database migrations

Add a new numbered SQL file to `backend/src/hedgefund/db/migrations`. Never edit
a migration that has been merged.
