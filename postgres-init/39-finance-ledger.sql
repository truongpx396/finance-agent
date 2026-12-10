-- The finance module's ledger: what the close assistant reads (app/domains/finance/store.py). Vendors' names, ERP invoices, cleaned bank lines and the rows that could not be read,
-- one tenant each (constitution Principle I): every table carries `tenant` and every statement names it. The agent has no write tool over any of it; a loader
-- (scripts/tools/finance_load.py, and later an ERP integration) replaces a tenant's ledger in one transaction, so running it again converges on the same rows.
--
-- Money is NUMERIC, never a float: reconciliation compares amounts for equality.
--
-- Existing deployments: the init run is for a NEW volume only; deploy/shared/appdata-migrate.sh applies this one to an existing database (every `up` and release). Re-runnable.
\connect appdata

CREATE TABLE IF NOT EXISTS fin_vendor_names (
    tenant TEXT NOT NULL,
    vendor TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (tenant, name)
);

CREATE TABLE IF NOT EXISTS fin_invoices (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    vendor TEXT NOT NULL,
    number TEXT NOT NULL,
    amount NUMERIC(20, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    PRIMARY KEY (tenant, id)
);

CREATE TABLE IF NOT EXISTS fin_bank_lines (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    posted DATE NOT NULL,
    amount NUMERIC(20, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    memo TEXT NOT NULL,
    counterparty TEXT NOT NULL,
    PRIMARY KEY (tenant, id)
);

-- What a period's reconciliation asks: one tenant's lines up to a day, oldest first.
CREATE INDEX IF NOT EXISTS fin_bank_lines_tenant_posted_idx ON fin_bank_lines (tenant, posted, id);

-- Rows a bank sent that the loader could not read (no amount, a date that is not a day). Kept so the data-quality report can say "2 rows excluded" and why.
CREATE TABLE IF NOT EXISTS fin_rejected_rows (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    source TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (tenant, id)
);
