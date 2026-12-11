-- Bank statements and the state of each month (app/core/statements.py).
--
-- `fin_statements`: what a bank said an account opened and closed with over some days. A statement is imported only when its lines explain the difference exactly (the check is code,
-- `statement_refusal`); this row is the proof it was checked, and one for the same account and last day cannot be replaced by a different one.
-- `fin_periods`: a month a person signed off (`reconciled`) or finalised (`locked`); a month with no row is open. A new bank line cannot be added to a month that is not open, and
-- `fin_period_events` keeps every change (who, from what, to what, when), append only: the audit trail of a sign-off.
--
-- Existing deployments: deploy/shared/appdata-migrate.sh applies this one (every `up` and release). Re-runnable.
\connect appdata

CREATE TABLE IF NOT EXISTS fin_statements (
    tenant TEXT NOT NULL,
    account TEXT NOT NULL,
    currency TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL CHECK (period_end >= period_start),
    opening NUMERIC(20, 2) NOT NULL,
    closing NUMERIC(20, 2) NOT NULL,
    line_count INTEGER NOT NULL CHECK (line_count >= 0),
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant, account, period_end)
);

CREATE TABLE IF NOT EXISTS fin_periods (
    tenant TEXT NOT NULL,
    period TEXT NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    state TEXT NOT NULL CHECK (state IN ('open', 'reconciled', 'locked')),
    changed_by TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant, period)
);

CREATE TABLE IF NOT EXISTS fin_period_events (
    id BIGSERIAL PRIMARY KEY,
    tenant TEXT NOT NULL,
    period TEXT NOT NULL,
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fin_period_events_tenant_period_idx ON fin_period_events (tenant, period, id);
