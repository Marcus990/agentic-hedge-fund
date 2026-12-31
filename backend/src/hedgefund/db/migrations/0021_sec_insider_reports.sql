-- One Form 4 per row. Clusters are calculated from whole reports, so the report is stored
-- as one JSON document instead of being spread over owner and trade tables. Reports without
-- open-market purchases are kept too, because an amendment can cancel an earlier purchase.
CREATE TABLE sec_insider_reports (
    accession_number TEXT PRIMARY KEY,
    issuer_cik       INTEGER NOT NULL,
    public_on        TEXT NOT NULL,
    report           TEXT NOT NULL
) STRICT;

CREATE INDEX sec_insider_reports_by_issuer ON sec_insider_reports (issuer_cik, public_on);
