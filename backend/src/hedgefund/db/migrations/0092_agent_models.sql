-- A null model resets one choice. Empty scope means the team default.
CREATE TABLE agent_models (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    model TEXT,
    changed_at TEXT NOT NULL,
    device_id TEXT NOT NULL REFERENCES devices(id)
) STRICT;
CREATE TRIGGER agent_models_are_immutable BEFORE UPDATE ON agent_models
BEGIN
    SELECT RAISE(ABORT, 'model choices are immutable');
END;
