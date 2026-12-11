-- The finance module's pending actions: what a person approved the assistant to record, waiting for the system that carries it out (app/domains/finance/store.py).
-- Two kinds today. `post_match`: a bank line settles an invoice, as the reconciliation rules decided it. `hold_payment`: an invoice must not be paid yet (a likely
-- duplicate of another, or its vendor's bank details changed and nothing has confirmed them). A hold only ever blocks; nothing here moves money.
--
-- Exactly once (constitution Principle IV): `tool_call_id` makes one call land once, and `idempotency_key` (derived by code from the kind, the invoice and the line, never
-- chosen by the model) makes the same decision land once however many times it is proposed, so a replayed turn records nothing new. One tenant per row (Principle I).
--
-- Existing deployments: deploy/shared/appdata-migrate.sh applies this one (every `up` and release). Re-runnable.
\connect appdata

CREATE TABLE IF NOT EXISTS fin_pending_actions (
    id BIGSERIAL PRIMARY KEY,
    tenant TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('post_match', 'hold_payment')),
    invoice_id TEXT NOT NULL,
    bank_line_id TEXT,
    reason TEXT NOT NULL,
    amount NUMERIC(20, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'released')),
    proposed_by TEXT NOT NULL,
    tool_call_id TEXT UNIQUE,
    idempotency_key TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant, idempotency_key)
);

-- What the payment run and the posting job ask: one tenant's open actions, by kind.
CREATE INDEX IF NOT EXISTS fin_pending_actions_open_idx ON fin_pending_actions (tenant, status, kind);
