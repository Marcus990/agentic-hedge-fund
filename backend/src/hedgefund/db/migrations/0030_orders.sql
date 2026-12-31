-- Paper orders and an append-only ledger. Positions and cash are always rebuilt
-- from these rows, so there is no stored balance that could drift.
CREATE TABLE order_tickets (
    id          TEXT PRIMARY KEY,
    pitch_id    TEXT,
    mode        TEXT NOT NULL CHECK (mode = 'paper'),
    symbol      TEXT NOT NULL,
    side        TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    limit_price TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
) STRICT;

-- One fill per ticket is what makes a repeated submission harmless.
CREATE TABLE fills (
    sequence  INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT NOT NULL UNIQUE REFERENCES order_tickets (id),
    price     TEXT NOT NULL,
    fees      TEXT NOT NULL,
    filled_at TEXT NOT NULL
) STRICT;

CREATE TABLE cash_movements (
    id          TEXT PRIMARY KEY,
    reason      TEXT NOT NULL,
    amount      TEXT NOT NULL,
    occurred_at TEXT NOT NULL
) STRICT;

CREATE TRIGGER order_tickets_no_update BEFORE UPDATE ON order_tickets
BEGIN
    SELECT RAISE(ABORT, 'order tickets are append-only');
END;

CREATE TRIGGER order_tickets_no_delete BEFORE DELETE ON order_tickets
BEGIN
    SELECT RAISE(ABORT, 'order tickets are append-only');
END;

CREATE TRIGGER fills_no_update BEFORE UPDATE ON fills
BEGIN
    SELECT RAISE(ABORT, 'fills are append-only');
END;

CREATE TRIGGER fills_no_delete BEFORE DELETE ON fills
BEGIN
    SELECT RAISE(ABORT, 'fills are append-only');
END;

CREATE TRIGGER cash_movements_no_update BEFORE UPDATE ON cash_movements
BEGIN
    SELECT RAISE(ABORT, 'cash movements are append-only');
END;

CREATE TRIGGER cash_movements_no_delete BEFORE DELETE ON cash_movements
BEGIN
    SELECT RAISE(ABORT, 'cash movements are append-only');
END;
