-- Whether real orders are allowed in a live account, and up to what size. Every change
-- is kept and the newest is in force. Without one, real orders are off.
CREATE TABLE live_trading_changes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id    TEXT NOT NULL REFERENCES accounts (id),
    largest_order TEXT,
    largest_day   TEXT,
    changed_at    TEXT NOT NULL,
    device_id     TEXT NOT NULL REFERENCES devices (id),
    nonce         TEXT UNIQUE REFERENCES signing_challenges (nonce),
    -- On means both limits and the signature that allowed them. Off means none of them.
    CHECK ((largest_order IS NULL) = (nonce IS NULL)),
    CHECK ((largest_day IS NULL) = (nonce IS NULL))
) STRICT;

CREATE INDEX live_trading_changes_by_account ON live_trading_changes (account_id, id);

CREATE TRIGGER live_trading_is_for_live_accounts BEFORE INSERT ON live_trading_changes
WHEN (SELECT mode FROM accounts WHERE id = NEW.account_id) IS NOT 'live'
BEGIN
    SELECT RAISE(ABORT, 'a paper account has no live trading');
END;

CREATE TRIGGER live_trading_needs_a_used_signature BEFORE INSERT ON live_trading_changes
WHEN NEW.nonce IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM signing_challenges
    WHERE nonce = NEW.nonce AND purpose = 'live-trading-on'
      AND subject = NEW.account_id AND consumed_at IS NOT NULL
)
BEGIN
    SELECT RAISE(ABORT, 'live trading needs its own signature');
END;

CREATE TRIGGER live_trading_changes_no_update BEFORE UPDATE ON live_trading_changes
BEGIN
    SELECT RAISE(ABORT, 'live trading changes are append-only');
END;

CREATE TRIGGER live_trading_changes_no_delete BEFORE DELETE ON live_trading_changes
BEGIN
    SELECT RAISE(ABORT, 'live trading changes are append-only');
END;
