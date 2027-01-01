-- Each question to an agent, from the moment it is asked. `sources` counts the facts the
-- agent was given, by where they came from. Only the finishing time is ever filled in.
CREATE TABLE agent_tasks (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES research_runs (id),
    agent       TEXT NOT NULL,
    symbol      TEXT,
    sources     TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT
) STRICT;

CREATE INDEX agent_tasks_by_run ON agent_tasks (run_id);
