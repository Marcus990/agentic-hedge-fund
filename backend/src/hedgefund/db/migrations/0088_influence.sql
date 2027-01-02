-- How much each analyst and source counts. Every change is kept and the newest is in
-- force, so an old decision can be traced to the levels behind it. Only levels that
-- differ from the defaults are stored, so the others follow better evidence later.
CREATE TABLE influence_changes (
    version    INTEGER PRIMARY KEY AUTOINCREMENT,
    body       TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    device_id  TEXT NOT NULL REFERENCES devices (id)
) STRICT;

CREATE TRIGGER influence_changes_are_immutable BEFORE UPDATE ON influence_changes
BEGIN
    SELECT RAISE(ABORT, 'influence changes are immutable');
END;
