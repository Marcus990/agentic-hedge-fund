-- Each challenge is one chance to sign one exact action. The signature is kept
-- with it as evidence of what was agreed to.
CREATE TABLE signing_challenges (
    nonce       TEXT PRIMARY KEY,
    device_id   TEXT NOT NULL REFERENCES devices (id),
    purpose     TEXT NOT NULL,
    subject     TEXT NOT NULL,
    digest      TEXT NOT NULL,
    decision    TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    consumed_at TEXT,
    signature   TEXT,
    CHECK ((consumed_at IS NULL) = (signature IS NULL))
) STRICT;

CREATE TRIGGER used_challenges_are_final BEFORE UPDATE ON signing_challenges
WHEN OLD.consumed_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'a challenge works once');
END;

-- What happened, in order. The latest kill switch entry is also its state.
CREATE TABLE activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    ticket_id   TEXT,
    device_id   TEXT REFERENCES devices (id),
    details     TEXT NOT NULL DEFAULT '[]'
) STRICT;

CREATE INDEX activity_by_kind ON activity (kind, id);

CREATE TRIGGER activity_is_immutable BEFORE UPDATE ON activity
BEGIN
    SELECT RAISE(ABORT, 'activity is immutable');
END;
