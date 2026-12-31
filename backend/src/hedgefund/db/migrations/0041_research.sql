-- One pass of the research team.
CREATE TABLE research_runs (
    id         TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    cutoff     TEXT NOT NULL
) STRICT;

-- Accepted work. Each agent gets one record per stock in a run.
CREATE TABLE research_records (
    id         TEXT PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES research_runs (id),
    kind       TEXT NOT NULL CHECK (kind IN ('scorecard', 'memo', 'pitch')),
    agent      TEXT NOT NULL,
    symbol     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    body       TEXT NOT NULL,
    UNIQUE (run_id, agent, symbol),
    CHECK ((kind = 'memo') = (agent = 'skeptic')),
    CHECK ((kind = 'pitch') = (agent = 'portfolio_manager'))
) STRICT;

CREATE INDEX research_records_by_time ON research_records (kind, created_at);

-- Work that failed or was blocked.
CREATE TABLE rejected_attempts (
    id         TEXT PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES research_runs (id),
    created_at TEXT NOT NULL,
    body       TEXT NOT NULL
) STRICT;

CREATE INDEX rejected_attempts_by_run ON rejected_attempts (run_id, created_at);

CREATE TRIGGER research_runs_are_immutable BEFORE UPDATE ON research_runs
BEGIN
    SELECT RAISE(ABORT, 'research runs are immutable');
END;

CREATE TRIGGER research_records_are_immutable BEFORE UPDATE ON research_records
BEGIN
    SELECT RAISE(ABORT, 'research records are immutable');
END;

CREATE TRIGGER rejected_attempts_are_immutable BEFORE UPDATE ON rejected_attempts
BEGIN
    SELECT RAISE(ABORT, 'rejected attempts are immutable');
END;
