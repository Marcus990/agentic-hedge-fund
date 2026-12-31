-- The primary key allows one decision per ticket, whatever the code above it does.
CREATE TABLE ticket_decisions (
    ticket_id  TEXT PRIMARY KEY,
    decision   TEXT NOT NULL CHECK (decision IN ('approve', 'skip')),
    digest     TEXT NOT NULL,
    device_id  TEXT NOT NULL REFERENCES devices (id),
    nonce      TEXT UNIQUE REFERENCES signing_challenges (nonce),
    decided_at TEXT NOT NULL,
    CHECK ((decision = 'approve') = (nonce IS NOT NULL))
) STRICT;

CREATE TRIGGER ticket_decisions_are_final BEFORE UPDATE ON ticket_decisions
BEGIN
    SELECT RAISE(ABORT, 'decisions are final');
END;

-- Written with the approval, so a crash cannot lose an approved order.
CREATE TABLE executions (
    ticket_id     TEXT PRIMARY KEY REFERENCES ticket_decisions (ticket_id),
    status        TEXT NOT NULL CHECK (status IN ('pending', 'submitted', 'rejected')),
    claimed_until TEXT,
    reference     TEXT,
    reasons       TEXT NOT NULL DEFAULT '[]'
) STRICT;

CREATE INDEX pending_executions ON executions (ticket_id) WHERE status = 'pending';
