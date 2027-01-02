-- A run either looks for ideas or checks on what the owner already holds.
ALTER TABLE research_runs ADD COLUMN purpose TEXT NOT NULL DEFAULT 'ideas'
    CHECK (purpose IN ('ideas', 'checkup'));

-- What the monitor said about each company or fund held. It never stores an amount.
CREATE TABLE checkups (
    id         TEXT PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES research_runs (id),
    symbol     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    body       TEXT NOT NULL,
    UNIQUE (run_id, symbol)
) STRICT;

CREATE INDEX checkups_by_symbol ON checkups (symbol, created_at);

CREATE TRIGGER checkups_are_immutable BEFORE UPDATE ON checkups
BEGIN
    SELECT RAISE(ABORT, 'checkups are immutable');
END;
