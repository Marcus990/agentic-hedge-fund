# API

The service the iPhone app talks to. It runs on the Mac, listens on `127.0.0.1`
and is meant to sit behind a private HTTPS proxy such as Tailscale Serve. Never
expose it to the open internet. It handles paper orders only.

## Conventions

- Every path starts with `/v1`. Bodies are JSON, and unknown fields are rejected.
- Every route needs `Authorization: Bearer <token>`, except `GET /v1/health` and
  `POST /v1/pairing`.
- Decimals are strings, such as `"42.5"`. Times are ISO 8601 in UTC, ending in `Z`.
- Every response has `Cache-Control: no-store`. Keep personal data out of the
  app's own HTTP cache too.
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
   uv run python -m hedgefund.api.cli pair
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
uv run python -m hedgefund.api.cli devices
uv run python -m hedgefund.api.cli revoke <device-id>
```
