# API

The service the iPhone app talks to. It runs on the Mac, listens on `127.0.0.1`
and is meant to sit behind a private HTTPS proxy such as Tailscale Serve. Never
expose it to the open internet. It handles paper orders only, in one or more accounts.

## Conventions

- Every path starts with `/v1`. Bodies are JSON, and unknown fields are rejected.
- Every route needs `Authorization: Bearer <token>`, except `GET /v1/health` and
  `POST /v1/pairing`.
- Decimals are strings, such as `"42.5"`. Read them with a decimal library, never as
  floats. Times are ISO 8601 in UTC, ending in `Z`.
- Every response has `Cache-Control: no-store`. Keep personal data out of the
  app's own HTTP cache too.
- [openapi.json](openapi.json) describes every body. Generate the app's types from it.
- base64url values follow RFC 4648 section 5 **without** `=` padding. Any other
  spelling is rejected.

Every error has the same shape. Branch on `code`, and show `message` to the user.
`fields` is filled only for `invalid_request`.

```json
{"error": {"code": "pairing_code_invalid", "message": "…", "fields": []}}
```

| Status | Code | Meaning |
|---|---|---|
| 401 | `unauthorized` | Missing, unknown or revoked token: pair again |
| 422 | `invalid_request` | Malformed request |
| 500 | `internal_error` | Unexpected failure on the Mac |

## Pairing

1. On the Mac, run this in `backend/`. The code works once, for five minutes, and
   replaces any earlier code.

   ```bash
   uv run python -m hedgefund pair
   ```

2. The app creates a P-256 key that needs Face ID for each use and never leaves
   the phone, then sends its public half:

   ```
   POST /v1/pairing
   {"code": "ABCDE-FGHJK", "device_name": "My iPhone", "public_key": "BGsX0fLh…"}
   → 201 {"device_id": "…", "token": "…"}
   ```

   `public_key` is the **uncompressed SEC1 point**: byte `0x04`, then X and Y as 32
   big-endian bytes each. That is 65 bytes, or 87 base64url characters. CryptoKit
   calls it `x963Representation`.

3. Store the token in the Keychain for this device only. It is shown once, and the
   Mac keeps only its hash.

| Status | Code | Meaning |
|---|---|---|
| 403 | `pairing_code_invalid` | Wrong, used, replaced or expired code |
| 429 | `pairing_locked` | Five wrong guesses: create a new code on the Mac |

`GET /v1/devices` lists devices and `DELETE /v1/devices/{id}` revokes one. If the
only phone is lost, use the Mac:

```bash
uv run python -m hedgefund devices
uv run python -m hedgefund revoke <device-id>
```

## Signed actions

Anything that could lose money or weaken a safeguard needs a fresh signature from
the key behind Face ID. All of them work the same way:

1. **Ask for a challenge.** The response holds the content to show, plus `purpose`,
   `nonce`, `subject`, `digest`, `decision` and `expires_at`.
2. **Show the content from that response**, never a copy loaded earlier. Recompute
   `digest` from it, and stop if it differs.
3. **Sign** the message below after Face ID.
4. **Send** `{"nonce": "…", "signature": "…"}`.

A challenge belongs to one device, works once and lasts two minutes, or until the
order expires if that is sooner. Asking again replaces the earlier challenge.

### Message, version 1

Six lines of UTF-8 joined by a single `\n` (byte `0x0A`), with no newline at the end:

```
agentic-hedge-fund/signed-action/v1
<purpose>
<nonce>
<subject>
<digest>
<decision>
```

Copy the last five values exactly from the challenge. The app should check that
`purpose`, `subject` and `decision` are the ones it expects:

| Action | `purpose` | `subject` | `decision` | Content behind `digest` |
|---|---|---|---|---|
| Approve an order | `order-approval` | ticket ID, lowercase | `approve` | `order` |
| Turn off the kill switch | `kill-switch-off` | `change_id` as text | `turn-off` | `change` |
| Allow real orders, or change their limits | `live-trading-on` | account ID, lowercase | `turn-on` | `change` |
| Close a position that stopped trading | `position-close` | stock symbol | `close` | `change` |
| Allow more risk | `preferences-change` | `preferences` | `apply` | `preferences` |

`digest` is the lowercase hex SHA-256 of the content as canonical JSON: the values
exactly as received, keys sorted, no spaces, UTF-8 without `\u` escapes. In
JavaScript, that is `JSON.stringify` on an object whose keys were added in sorted
order.

### Signature

- ECDSA on P-256 with SHA-256. The signing call hashes the message, so do not hash
  it first.
- Encode it as **r then s**, 32 big-endian bytes each: 64 bytes, or 86 base64url
  characters. CryptoKit calls this `rawRepresentation`. Security framework calls
  return DER, which must be converted.
- **Use the lower s.** If s is greater than n/2, send n − s instead, where n is
  `FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551`. Apple's
  APIs return a high s about half the time, and the server refuses it.

### Test vectors

The key is the public example from RFC 6979, appendix A.2.5. Never use it for a
real device. Signing may be randomized, so check `message` and `public_key` for
equality, and check signatures by verifying them. A backend test reads this block.

```json test-vectors
{
  "private_key_hex": "c9afa9d845ba75166b5c215767b1d6934e50c3db36e89b127b8a622b120f6721",
  "public_key": "BGD-1LolWp0xyWHrdMY1bWjASbiSO2H6bOZpYi5g8p-2eQP-EAi4vJmkGunpVii8ZPLxsgwtfp9Rd6PClNRGIpk",
  "canonical_order": "{\"account_id\":\"00000000-0000-4000-8000-000000000001\",\"created_at\":\"2026-01-05T14:00:00Z\",\"expires_at\":\"2026-01-05T14:15:00Z\",\"id\":\"6f1c2b1e-8f0a-4c8e-9b57-0d5c1f2a3b4c\",\"limit_price\":\"42.5\",\"mode\":\"paper\",\"pitch_id\":null,\"quantity\":10,\"side\":\"buy\",\"symbol\":\"ACME\"}",
  "message": "agentic-hedge-fund/signed-action/v1\norder-approval\nAAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8\n6f1c2b1e-8f0a-4c8e-9b57-0d5c1f2a3b4c\n32bb2541a67aa1ecb3d52cf103c5fac50a6f9439ce5eb02875f0742922761e3f\napprove",
  "message_sha256": "10510cd294f899e2f410716aba00a117688d4dfb059b7e2577241130b4babdf2",
  "valid_signature": "47koKQsZV4vlsyHLlaqc0H6YrGWm6YnES6x_sMA4BzF2In4CMkTwkFBKvLGXBP3CBOmlTV8LYxJ-ONwk2fALTQ",
  "rejected_high_s_signature": "47koKQsZV4vlsyHLlaqc0H6YrGWm6YnES6x_sMA4BzGJ3YH8zbsPcK-1Q05o-wI9t_1VYEgMO3J1gO6eInMaBA"
}
```

### Errors

| Status | Code | What the app should do |
|---|---|---|
| 403 | `challenge_not_found`, `challenge_expired` | Ask for a new challenge |
| 409 | `challenge_mismatch` | The content changed: show the new content |
| 409 | `challenge_used` | Reload the state |
| 403 | `signature_invalid` | Check the encoding, or pair again if the key was reset |
| 403 | `device_revoked` | Pair again |

## Orders

| Route | Signature | Purpose |
|---|---|---|
| `GET /v1/tickets/{id}` | no | The order and its state |
| `POST /v1/tickets/{id}/challenge` | no | Start an approval |
| `POST /v1/tickets/{id}/approve` | **yes** | Approve and try to send the order |
| `POST /v1/tickets/{id}/skip` | no | Decline for good |

| State | Meaning |
|---|---|
| `awaiting_decision` | Can be approved or skipped |
| `expired`, `skipped` | Closed without an order |
| `approved` | Approved, and about to be sent. A paper order waits until it expires, a real one for five minutes |
| `check_broker` | A real order went out, and nobody knows whether moomoo has it. It is never sent again |
| `submitted` | The broker has the order. Read `progress` for what became of a real one |
| `rejected` | A risk rule, the broker or a safeguard stopped it. See `reasons` |

For a real order, `progress` holds its `state` at moomoo (`working`, `partly_filled`,
`filled`, `cancelled` or `failed`), `filled_quantity`, `average_price` and `problem`. It
is `null` if moomoo cannot say right now, and always for a paper order. In the state
`check_broker`, ask the owner to look in moomoo. The Mac keeps looking for a week.

If a request to approve fails or times out, **read the ticket before trying again**.
The approval may have been stored. Other errors are `ticket_not_found` (404),
`ticket_already_decided`, `ticket_expired` and `kill_switch_on` (409).

After an approval is stored, the Mac checks the risk rules, device, kill switch,
order contents and expiry again before it sends anything. If the Mac crashes, it
picks up the approval later and first asks the broker whether it already has the
order. That makes a second order impossible as long as the broker treats the ticket
ID as unique.

## Positions that stopped trading

| Route | Signature |
|---|---|
| `POST /v1/positions/{symbol}/close/challenge` | no |
| `POST /v1/positions/{symbol}/close` | **yes** |

A company can be bought, go bankrupt or leave the exchange. No order can sell its shares
then, so the owner closes the position at what was paid for each share, or `"0"`. This
changes only the paper account. A holding with `stopped_trading` can be closed, which
means that it had no price for five days while the market had others.

```
POST /v1/positions/ACME/close/challenge
{"price_per_share": "42.5"}
POST /v1/positions/ACME/close
{"price_per_share": "42.5", "answer": {"nonce": "…", "signature": "…"}}
```

Errors are `position_not_found` (404), `position_still_trades` and `kill_switch_on` (409).
If the answer is lost, read the portfolio before trying again.

## Sell a holding

`POST /v1/positions/{symbol}/sell` with `{"quantity": 10}` writes down a sell order and
returns it as `ticket`, with `warnings` to show before the owner decides. It sells nothing
and needs no signature. The order is then approved or skipped like any other, with
`/v1/tickets/{id}`, and expires when the market closes.

Only one sell order for each stock can be open. A new one skips an earlier one that waits
for a decision. The lowest price is 1% below the last one.

Errors are `position_not_found` (404), and `not_enough_shares`, `price_unavailable`,
`sale_in_progress`, `sale_not_allowed` and `kill_switch_on` (409).

## Kill switch

| Route | Signature |
|---|---|
| `GET /v1/kill-switch` | no |
| `POST /v1/kill-switch/on` | no |
| `POST /v1/kill-switch/off/challenge` | no |
| `POST /v1/kill-switch/off` | **yes** |

While it is on, nothing can be approved, and approved orders that have not been sent
are rejected for good. It cannot recall an order that the broker already has.

## Accounts

| Route | Purpose |
|---|---|
| `GET /v1/accounts` | Every account, oldest first, with its `mode` |
| `POST /v1/accounts` | Open a practice account with `{"name": "…", "starting_cash": "10000"}` |
| `PATCH /v1/accounts/{id}` | Rename it with `{"name": "…"}` |
| `GET /v1/accounts/moomoo` | Real accounts at moomoo, by their last digits |
| `POST /v1/accounts/moomoo` | Show one of them with `{"name": "…", "ending": "1234"}` |

Each account has its own orders, cash and holdings. Every route about today's ideas,
the portfolio, results, trade counts or a position needs `?account_id=`. There is no
default, so nothing lands in the wrong account. An order names its own account, and
that is part of what the phone signs.

An account with the mode `live` holds real money. Its figures come from moomoo at each
request. Until real orders are on, selling in it is refused with `account_is_read_only`
(409), and `can_sell` in the portfolio is `false`. A position in it can never be closed by
hand. `sellable_shares` leaves out shares in an open order to sell. `total_value` is
moomoo's own total in US dollars, and `other_holdings` lists what the rules cannot judge,
such as Canadian stocks. Whole account numbers never leave the Mac.

Errors are `account_not_found` and `broker_account_not_found` (404), and
`account_name_taken`, `too_many_accounts` and `broker_account_taken` (409).
`broker_not_connected` (503) needs a new sign-in on the Mac, and `broker_unavailable`
(503) passes by itself.

### Real orders

| Route | Signature |
|---|---|
| `GET /v1/accounts/{id}/live-trading` | no |
| `POST /v1/accounts/{id}/live-trading/on/challenge` | no |
| `POST /v1/accounts/{id}/live-trading/on` | **yes** |
| `POST /v1/accounts/{id}/live-trading/off` | no |

Real orders start off in every live account, and `limits` is then `null`. Turning them on
needs `{"limits": {"largest_order": "500", "largest_day": "1000"}}` in US dollars, which
the owner signs. Changing the limits is the same request. This only gives permission, and
each order still needs its own signature. `allowed_by_broker` is `false` until the owner
has run `connect-moomoo --allow-orders` on the Mac, and then the limits alone do nothing.

The rules for practice orders judge real ones too, with moomoo's prices, cash, holdings and
trades. Orders that are not filled yet count as if they were. A sale above `largest_order`
is refused with `order_above_limit` (409), and ideas are sized to fit it. In a practice
account these routes answer `account_is_paper` (409).

## Screens

| Route | Screen | Returns |
|---|---|---|
| `GET /v1/today` | Home | Ideas from the last 24 hours, each with a pitch, an order or both |
| `GET /v1/runs/latest` | Agents | What the team did last, company by company, even without an idea |
| `GET /v1/runs/latest/activity` | Agents | Each source and agent, what flows between them, and who is working now |
| `GET /v1/pitches/{id}` | Home, Track record | A pitch with the scorecards and skeptic memo behind it |
| `GET /v1/portfolio` | Home | The latest snapshot. Show `as_of`, because it may be old |
| `GET /v1/team?limit=10` | Track record | Results of the ideas and of each analyst, and research for the latest pitches |
| `GET /v1/activity?limit=20` | Activity | Decisions, outcomes and changes, newest first |
| `GET /v1/trade-counts` | Activity | Trades in the last 7 and 365 days |

`latest_run` in Today says whether the research finished. After `cut_short` or
`stopped`, having no ideas says nothing about the companies. `run_not_found` (404)
means that the team has not run yet.

An idea with no `ticket` was stopped by the rules, so there is nothing to approve.
`portfolio_unavailable` (503) means the Mac has no snapshot yet, not that the
account is empty.

For older activity, pass `next_cursor` back as `cursor` until it is `null`. New
entries do not shift the pages.

## Preferences

| Route | Signature | Purpose |
|---|---|---|
| `GET /v1/preferences` | no | Preferences and risk limits |
| `POST /v1/preferences/challenge` | no | Start a change that allows more risk |
| `PUT /v1/preferences` | **only to allow more risk** | Replace all preferences |

Send **every** field, because a missing limit is rejected instead of reset:

```
PUT /v1/preferences
{"preferences": {…}, "answer": null}
```

If this returns `signature_required` (403), post the same `preferences` to
`/challenge`, show what `loosens` lists, sign, and send the `preferences` from that
response with `"answer": {"nonce": "…", "signature": "…"}`.

These count as allowing more risk: raising a maximum or a warning level, lowering
the minimum order or the early-sale warning, removing an exclusion, and lengthening
the time horizon. So does any change to a setting whose direction nobody has
declared in `approvals/loosening.py`.

## Agent models

A paired device can read `GET /v1/models` and send one change to `PUT /v1/models`.
The required `agent` field names an active desk, or is null for the team default.
The required `model` field is one of the returned options, or null to inherit.
The response includes the effective model for each agent and whether it has an
individual override. A change affects the next run and grants no order permissions.
