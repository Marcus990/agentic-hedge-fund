-- Positions that ended without a sale, such as a buyout or a bankruptcy. The nonce
-- links to the owner's signature. Together with fills, these rebuild the positions.
CREATE TABLE position_closures (
    id        TEXT PRIMARY KEY,
    symbol    TEXT NOT NULL,
    quantity  INTEGER NOT NULL CHECK (quantity > 0),
    price     TEXT NOT NULL,
    closed_at TEXT NOT NULL,
    nonce     TEXT NOT NULL UNIQUE REFERENCES signing_challenges (nonce)
) STRICT;

CREATE TRIGGER position_closures_no_update BEFORE UPDATE ON position_closures
BEGIN
    SELECT RAISE(ABORT, 'position closures are append-only');
END;

CREATE TRIGGER position_closures_no_delete BEFORE DELETE ON position_closures
BEGIN
    SELECT RAISE(ABORT, 'position closures are append-only');
END;
