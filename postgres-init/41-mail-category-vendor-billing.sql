-- The team mailbox's closed list of categories gains `vendor_billing` (a supplier writing about how or where it is paid; routed to the finance domain's playbook
-- `mail-vendor-bank-change`). The list is a CHECK on `mail_items.category` (32-mail-items.sql), and re-running the table's own creation script does not replace a CHECK, so an existing
-- database keeps the old list until this runs; a new volume runs 32 and then this. Dropping then adding the constraint in one transaction is safe to run again.
--
-- Existing deployments: deploy/shared/appdata-migrate.sh applies this one (every `up` and release).
\connect appdata

BEGIN;
ALTER TABLE mail_items DROP CONSTRAINT IF EXISTS mail_items_category_check;
ALTER TABLE mail_items ADD CONSTRAINT mail_items_category_check CHECK (category IN ('complaint', 'outage', 'lead', 'vendor_billing', 'other'));
COMMIT;
