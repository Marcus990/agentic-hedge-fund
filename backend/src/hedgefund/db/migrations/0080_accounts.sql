-- Several accounts side by side. Each keeps its own orders, cash and positions, and
-- is paper or live for good. Everything stored so far belongs to the practice account.
CREATE TABLE accounts (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    mode       TEXT NOT NULL CHECK (mode IN ('paper', 'live')),
    created_at TEXT NOT NULL
) STRICT;

CREATE TRIGGER accounts_keep_their_mode BEFORE UPDATE ON accounts
WHEN NEW.id IS NOT OLD.id OR NEW.mode IS NOT OLD.mode OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'only the name of an account can change');
END;

CREATE TRIGGER accounts_no_delete BEFORE DELETE ON accounts
BEGIN
    SELECT RAISE(ABORT, 'accounts are never deleted');
END;

INSERT INTO accounts (id, name, mode, created_at)
VALUES ('00000000-0000-4000-8000-000000000001', 'Practice', 'paper', '2026-01-01T00:00:00Z');

CREATE TABLE account_order_tickets (
    id          TEXT PRIMARY KEY,
    account_id  TEXT NOT NULL REFERENCES accounts (id),
    pitch_id    TEXT,
    mode        TEXT NOT NULL CHECK (mode IN ('paper', 'live')),
    symbol      TEXT NOT NULL,
    side        TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    limit_price TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
) STRICT;

INSERT INTO account_order_tickets
SELECT id, '00000000-0000-4000-8000-000000000001', pitch_id, mode, symbol, side, quantity,
       limit_price, created_at, expires_at
FROM order_tickets ORDER BY rowid;

CREATE TABLE account_fills (
    sequence  INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT NOT NULL UNIQUE REFERENCES account_order_tickets (id),
    price     TEXT NOT NULL,
    fees      TEXT NOT NULL,
    filled_at TEXT NOT NULL
) STRICT;

INSERT INTO account_fills SELECT sequence, ticket_id, price, fees, filled_at FROM fills;

CREATE TABLE account_cash_movements (
    account_id  TEXT NOT NULL REFERENCES accounts (id),
    id          TEXT NOT NULL,
    reason      TEXT NOT NULL,
    amount      TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    PRIMARY KEY (account_id, id)
) STRICT;

INSERT INTO account_cash_movements
SELECT '00000000-0000-4000-8000-000000000001', id, reason, amount, occurred_at
FROM cash_movements ORDER BY rowid;

CREATE TABLE account_position_closures (
    id         TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts (id),
    symbol     TEXT NOT NULL,
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    price      TEXT NOT NULL,
    closed_at  TEXT NOT NULL,
    nonce      TEXT NOT NULL UNIQUE REFERENCES signing_challenges (nonce)
) STRICT;

INSERT INTO account_position_closures
SELECT id, '00000000-0000-4000-8000-000000000001', symbol, quantity, price, closed_at, nonce
FROM position_closures ORDER BY rowid;

-- Fills go first, because they refer to the tickets.
DROP TABLE fills;
DROP TABLE order_tickets;
DROP TABLE cash_movements;
DROP TABLE position_closures;
ALTER TABLE account_order_tickets RENAME TO order_tickets;
ALTER TABLE account_fills RENAME TO fills;
ALTER TABLE account_cash_movements RENAME TO cash_movements;
ALTER TABLE account_position_closures RENAME TO position_closures;

CREATE INDEX order_tickets_by_account ON order_tickets (account_id);
CREATE INDEX position_closures_by_account ON position_closures (account_id);

-- A ticket can never be for an account of the other mode.
CREATE TRIGGER order_tickets_match_their_account BEFORE INSERT ON order_tickets
WHEN NEW.mode IS NOT (SELECT mode FROM accounts WHERE id = NEW.account_id)
BEGIN
    SELECT RAISE(ABORT, 'the order and its account have different modes');
END;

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

CREATE TRIGGER position_closures_no_update BEFORE UPDATE ON position_closures
BEGIN
    SELECT RAISE(ABORT, 'position closures are append-only');
END;

CREATE TRIGGER position_closures_no_delete BEFORE DELETE ON position_closures
BEGIN
    SELECT RAISE(ABORT, 'position closures are append-only');
END;
