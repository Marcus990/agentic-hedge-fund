-- What each daily run did, step by step. `body` is updated while the run is going.
CREATE TABLE daily_runs (
    id          TEXT PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    body        TEXT NOT NULL
) STRICT;

CREATE INDEX daily_runs_by_start ON daily_runs (started_at);
