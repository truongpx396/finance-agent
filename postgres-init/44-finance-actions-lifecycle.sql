-- The rest of a pending action's life (postgres-init/40-finance-actions.sql, app/domains/finance/usecases.py): what supports it, how a hold is lifted and how a posted match is carried out.
--
-- `evidence`: what backs a claim the rules cannot re-derive. A hold for `bank_details_changed` carries the id of the vendor email behind it (`mail:<id>`), checked to exist and to be
-- filed as vendor billing when the hold is recorded.
-- `released_*`: who lifted a hold, when and why. A released hold gives up its idempotency key (the code appends `#released-<id>`), so the same invoice can be held again later:
-- a vendor can change its bank details twice.
-- `completed_*`: who carried out a posted match, when, and the ERP's own reference for it (a QuickBooks BillPayment id, a batch number). Status `done` is set only then, by a person,
-- after the ERP took the journal: an export alone changes nothing.
--
-- Existing deployments: deploy/shared/appdata-migrate.sh applies this one (every `up` and release). Re-runnable.
\connect appdata

ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS evidence TEXT;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS released_by TEXT;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS released_at TIMESTAMPTZ;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS release_reason TEXT;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS completed_by TEXT;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ;
ALTER TABLE fin_pending_actions ADD COLUMN IF NOT EXISTS completed_ref TEXT;
