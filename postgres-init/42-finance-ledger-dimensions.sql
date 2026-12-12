-- The finance ledger's dimensions: which way money moved, which bank account, what kind of invoice and its dates (app/core/reconciliation.py `Direction`, `InvoiceKind`).
-- Amounts stay positive (`CHECK (amount > 0)` is unchanged): a sign means debit on one bank and credit on another, so the direction is its own column and a flipped sign cannot turn a
-- refund into a payment. A vendor's credit note (QuickBooks's VendorCredit) is an invoice row of kind `credit_note`: it is never matched to a payment and never counted as owed.
-- `account` is where a line was posted; a line's id stays unique in the tenant (an importer qualifies the bank's id with the account), so the key does not change. `issued` and `due` are the
-- ERP's own dates and null where the source has none (a row loaded before this script).
--
-- Existing deployments: deploy/shared/appdata-migrate.sh applies this one (every `up` and release). Re-runnable: every column is `ADD COLUMN IF NOT EXISTS`, and each row already there takes
-- the default that says what it was (a payment out, on the main account, a plain invoice), which is what the ledger meant before this script.
\connect appdata

ALTER TABLE fin_bank_lines ADD COLUMN IF NOT EXISTS direction TEXT NOT NULL DEFAULT 'out' CHECK (direction IN ('out', 'in'));
ALTER TABLE fin_bank_lines ADD COLUMN IF NOT EXISTS account TEXT NOT NULL DEFAULT 'main';
ALTER TABLE fin_invoices ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'invoice' CHECK (kind IN ('invoice', 'credit_note'));
ALTER TABLE fin_invoices ADD COLUMN IF NOT EXISTS issued DATE;
ALTER TABLE fin_invoices ADD COLUMN IF NOT EXISTS due DATE;
