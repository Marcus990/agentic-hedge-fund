-- Stock calls by public creators, typed in from the owner's own notes.
-- Rows are permanent, so a bad call cannot be dropped to flatter a record.
CREATE TABLE creator_calls (
    id          TEXT PRIMARY KEY,
    creator     TEXT NOT NULL,
    creator_key TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    stance      TEXT NOT NULL CHECK (stance IN ('bullish', 'bearish', 'neutral')),
    said_on     TEXT NOT NULL,
    link        TEXT NOT NULL,
    entered_by  TEXT NOT NULL,
    sponsorship TEXT,
    logged_at   TEXT NOT NULL,
    UNIQUE (creator_key, symbol, stance, said_on, link)
) STRICT;

CREATE INDEX creator_calls_by_day ON creator_calls (said_on);

CREATE TRIGGER creator_calls_keep_values BEFORE UPDATE ON creator_calls
BEGIN
    SELECT RAISE(ABORT, 'creator calls are permanent');
END;

CREATE TRIGGER creator_calls_keep_rows BEFORE DELETE ON creator_calls
BEGIN
    SELECT RAISE(ABORT, 'creator calls are permanent');
END;
