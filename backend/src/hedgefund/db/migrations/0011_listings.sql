-- The current list of US-listed securities. Only the newest list is kept, because it is
-- used to decide what may be bought today and never to judge the past.
CREATE TABLE listings (
    symbol       TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    type_code    TEXT,
    exchange     TEXT,
    retrieved_at TEXT NOT NULL
) STRICT;
