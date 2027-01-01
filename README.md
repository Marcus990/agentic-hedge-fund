# Agentic Hedge Fund

A small team of AI research agents that studies US-listed stocks, argues about
them, and brings a few well-sourced ideas to a human who makes every decision.

> **Status: early MVP.** It trades on paper. It can send a real order to the
> owner's own moomoo account only after they turn that on, and then only with their
> Face ID on each exact order. It is a personal software project, not investment, tax
> or legal advice.

## How it works

1. **Collectors** save filings, prices and trend data with a source and time.
2. A **screener** (plain code) narrows the market to a handful of candidates.
3. **Research agents** score each candidate separately.
4. A **skeptic** writes the strongest case against it.
5. A **portfolio manager** proposes zero to three ideas. Zero is normal.
6. **Risk rules** (plain code) can block any idea, and no agent can override them.
7. **You** approve or skip in the iPhone app with Face ID.

See [the plan](docs/PLAN.md) and [the architecture](docs/ARCHITECTURE.md).

## Repository layout

| Path | What it holds |
|---|---|
| `backend/` | Python service: data, agents, risk rules, API |
| `mobile/` | React Native (Expo) app |
| `docs/` | Plan, architecture and decision records |

## Getting started

Install [uv](https://docs.astral.sh/uv/), then:

```bash
cd backend
uv sync
cp .env.example .env   # add your own keys; this file is never committed
uv run pytest
```

[The runbook](docs/RUNBOOK.md) explains setup, daily use and connecting the phone.

The iPhone app needs Node 24 (or 22.13 and later):

```bash
cd mobile
npm ci
npm run check
```

The runbook also explains [how to install it on an iPhone](docs/RUNBOOK.md#install-the-iphone-app).

See [CONTRIBUTING.md](CONTRIBUTING.md) for how changes are made.
