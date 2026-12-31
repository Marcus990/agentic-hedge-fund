-- Phones that may use the API. Only hashes of codes and tokens are stored.
CREATE TABLE pairing_codes (
    code_hash       TEXT PRIMARY KEY,
    expires_at      TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    used_at         TEXT
) STRICT;

CREATE TABLE devices (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    public_key TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    paired_at  TEXT NOT NULL,
    revoked_at TEXT
) STRICT;

-- A revoked device must be paired again, which needs a new code from the Mac.
CREATE TRIGGER revoked_devices_stay_revoked BEFORE UPDATE ON devices
WHEN OLD.revoked_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'revoked devices stay revoked');
END;
