-- Senators report in the same way, so both chambers share one table.
ALTER TABLE congress_reports
    ADD COLUMN chamber TEXT NOT NULL DEFAULT 'house' CHECK (chamber IN ('house', 'senate'));
