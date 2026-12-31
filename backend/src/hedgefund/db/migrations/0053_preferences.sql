-- Every version is kept. The newest is in force, and `nonce` links to the
-- signature that allowed it when one was needed.
CREATE TABLE preferences (
    version    INTEGER PRIMARY KEY AUTOINCREMENT,
    body       TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    device_id  TEXT NOT NULL REFERENCES devices (id),
    nonce      TEXT UNIQUE REFERENCES signing_challenges (nonce)
) STRICT;

CREATE TRIGGER preferences_are_immutable BEFORE UPDATE ON preferences
BEGIN
    SELECT RAISE(ABORT, 'preferences are immutable');
END;
