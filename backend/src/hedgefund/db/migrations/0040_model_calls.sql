-- Every model request, saved before it is sent. An unsettled row holds the most
-- the call could cost. A settled row holds the reported usage and never changes.
CREATE TABLE model_calls (
    id                 TEXT PRIMARY KEY,
    model              TEXT NOT NULL,
    purpose            TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    settled_at         TEXT,
    input_tokens       INTEGER NOT NULL CHECK (input_tokens >= 0),
    cache_write_tokens INTEGER NOT NULL CHECK (cache_write_tokens >= 0),
    cache_read_tokens  INTEGER NOT NULL CHECK (cache_read_tokens >= 0),
    output_tokens      INTEGER NOT NULL CHECK (output_tokens >= 0),
    cost_usd           TEXT NOT NULL
) STRICT;

CREATE TRIGGER settled_model_calls_are_immutable BEFORE UPDATE ON model_calls
WHEN OLD.settled_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'settled model calls are immutable');
END;

CREATE TRIGGER model_calls_are_permanent BEFORE DELETE ON model_calls
BEGIN
    SELECT RAISE(ABORT, 'model calls are permanent');
END;

CREATE INDEX model_calls_by_time ON model_calls (created_at);
