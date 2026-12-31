-- Every sourced observation. Rows are never updated: a correction is a new fact.
CREATE TABLE facts (
    id           TEXT PRIMARY KEY,
    symbol       TEXT,
    source       TEXT NOT NULL,
    source_url   TEXT,
    metric       TEXT NOT NULL,
    value        TEXT,
    text         TEXT,
    unit         TEXT,
    published_at TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    CHECK (value IS NOT NULL OR text IS NOT NULL)
) STRICT;

CREATE INDEX facts_by_symbol ON facts (symbol, metric, published_at);

CREATE TRIGGER facts_are_immutable BEFORE UPDATE ON facts
BEGIN
    SELECT RAISE(ABORT, 'facts are immutable');
END;
