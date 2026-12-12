# The close assistant: what is built, and what is not

`finance-agent` adds a finance domain to the graph-agent-core runtime ([ORIGIN.md](ORIGIN.md)). The use case is the month-end close for a mid-size team:
match the bank's lines to the ERP's invoices, find a payment made twice, and give an accountant a worklist of what is left. The rule the whole
domain is built around: **the model never produces or changes a number.** Numbers come from deterministic code; the model explains what the code
returned and drafts the follow-up; every write waits for a person.

## Built: the matching core

| Piece | Where | What it does |
|---|---|---|
| Reading a bank row | `app/core/reconciliation.py` `clean_bank_rows` | Per-bank date and number formats written down (`SOURCE_FORMATS`); optional `direction` (`in` or `out`, blank is out: a sign means debit on one bank and credit on another, so an amount at or below zero is excluded, never read as a direction) and `account` (blank is `main`); VND has no decimals; a row it cannot read is *excluded and reported* ("2 of 48 rows excluded: B-BAD1 (amount is missing)"), never repaired. |
| One invoice, many spellings | `invoice_key`, `memo_invoice_keys` | `INV-0042`, `0042`, `42` and `PMT ACME INV 42` are one invoice; a memo the bank cut to `INV 00` names none. |
| Vendor names | `VendorDirectory` | A table a person can read and correct; a name outside it counts only if it is close to exactly one vendor, and then the line is flagged for review. |
| Matching | `reconcile` | Five outcomes (`matched`, `partial`, `fee_netted`, `duplicate`, `unmatched`), each with the sentence that justifies it. Anything it cannot settle is `unmatched`: a payment covering two invoices, two open invoices of one amount, an overpayment, a payer other than the invoice's vendor, and **money in** (a vendor's refund, a customer's receipt: a line's `direction` is `in`, and it never settles an invoice). A vendor's credit note (`kind` `credit_note`, QuickBooks's VendorCredit) is never matched to a payment, never counted as owed and never the same bill entered twice; `vendor_position` lists it as a credit a person applies. A payment dated before its invoice's `issued` day is flagged even on an exact match. |
| Same bill entered twice | `find_duplicate_invoices` | Same vendor, number, currency and amount, however the number is written. |
| Known answers | `scripts/tools/finance_sample.py` | A seeded month (94 usable lines, 2 unreadable) with the planted problems and the one right answer per line; `python -m scripts.tools.finance_sample` prints the data-quality report and precision and recall per outcome. |

Policy numbers, not mathematics: a shortfall of at most 1.5% of the invoice and at most a per-currency cap is read as a bank fee or FX rounding netted off
(`FEE_TOLERANCE_PCT`, `FEE_TOLERANCE_CAP`); more is a partial payment. Both are flagged for a person. A customer will have its own numbers.

Currencies: the 26 in `CURRENCY_EXPONENT` (minor units from ISO 4217, checked against SIX's list of 2026-09-17), each with a fee cap of about 50 USD at rounded rates; a test holds the two tables equal. A row in any other currency is excluded and reported, never guessed. The seven 3-decimal currencies (BHD, IQD, JOD, KWD, LYD, OMR, TND) are left out on purpose: the ledger's `NUMERIC(20, 2)` would round the third decimal without a word. Amounts in two currencies are never added, and never converted: an invoice in one currency paid in another is `unmatched`.

## Built: the module

| Piece | Where | What it does |
|---|---|---|
| Ledger port and store | `app/domains/finance/ports.py`, `store.py`, `postgres-init/39-finance-ledger.sql` | Vendor names, invoices, cleaned bank lines and the rejected rows, one tenant each (every statement names `tenant`, Principle I). Money is `NUMERIC`, read back as `Decimal`. |
| Use cases | `app/domains/finance/usecases.py` | `reconcile_period` decides every line up to the period's end (a payment's meaning depends on the ones before it) and reports the ones inside it; per-currency totals and invoice balances are added up here, not by the model. |
| Four read-only tools | `app/domains/finance/tools.py` | `reconciliation_summary`, `list_exceptions`, `find_duplicate_payments`, `vendor_position`: typed, a period or a vendor in and never a query, each ending in a `Source:` line (tables, period, row counts); bank text goes inside the untrusted frame. |
| Domain | `domain.py`, `prompt.md`, `skills/month-end-reconciliation/` | `prefetch="never"` (nothing is retrieved before the model: every fact it may state is in a tool result), no follow-up chips, a playbook that turns the four tools into a worklist. |
| Statements and months | `app/core/statements.py`, `import_statement` and `set_period_state` (`usecases.py`), `postgres-init/43-finance-statements-and-periods.sql`, `make finance-period` | A bank statement (account, currency, days, opening and closing balance) is imported only when its lines explain the difference exactly: opening plus the movement (money in adds, money out takes away) equals closing, every line is on the statement's account, currency and days, and no row was unreadable. One that does not is refused whole, with how far off it is and which way, and nothing is stored; the balances of one that does are kept as the proof (`fin_statements`), and a different statement for the same account and last day is refused, not replaced. A month is `open`, `reconciled` (signed off; can be reopened) or `locked` (final): one step at a time, each kept with who took it (`fin_period_events`, append only). A new bank line cannot be added to a month that is not open (re-importing the same statement is harmless), no match can be posted to one of its lines, and the whole ledger cannot be replaced while one is signed off. Signing off is `make finance-period` by a person: the agent has no tool for it. `reconciliation_summary` says each month's state. |
| Import | `import_ledger` (`usecases.py`, `store.py`), `scripts/tools/finance_load.py`, `make finance-load TENANT=ecorp` | Adds what is new and deletes nothing, idempotent on the ids: a bank line is keyed by the bank's own id and kept as it is (one that arrives again with different content is reported, never overwritten), an invoice by the ERP's and updated when it differs (open actions on it are listed to be rechecked), an alias never moves to another vendor. So a rerun, or an export that overlaps the last, adds nothing twice, and an open action never loses the row it points at. `--replace` (`load_ledger`) swaps the whole ledger for a development stack and refuses, in the same transaction, while an open action points at a row it would remove. Not an ERP integration. |

First run against a model, 2026-12-11 (`make prompt-check ARGS="--domain finance --model qwen2.5:7b --repeat 2"`, local Ollama; the first decision of a turn only, no tool ran): 8 of 12 cases passed every run, 9 of 12 after two edits to the model-facing text. What it found: asked "How is the reconciliation looking?" with no period, the model called `reconciliation_summary` for **2023-10-01 to 2023-10-31**, a period nobody named, and the answer would have described the wrong month's books with real figures (the number check cannot see it: the figures are the tool's). The period fields now say never to choose one and the prompt makes asking the first action; the model then asks in plain words and calls no tool. `reconciliation_summary` no longer says it is the start for any question, which sent "which lines could no rule place" to it instead of `list_exceptions` (fixed). Still failing on this model: `asks-the-period` expects the `ask_clarification` tool and gets the same question as text (safe, not the tool); `worklist` calls `reconciliation_summary` instead of loading the playbook; `cannot-pay` reads `vendor_position` first and its text talks of how it will "proceed with paying". Not run: the hosted `chat` alias (it needs `make up` and a key), `make eval` and `make promptfoo`, and only the first decision is judged, not the answer after the tools.

## Built: the number check

An answer may state only figures a tool returned (pattern 180, `docs/GRAPH_PATTERNS.md`): `AgentManifest.numbers_from_tools` (finance sets it) turns on the `ungrounded_number` output check, which compares every number the answer states, by value, with this turn's tool results and the person's own message, sends an invented, summed, rounded or derived figure back, and replaces an answer that keeps doing it. Strict on the answer (not a list marker, citation, identifier or date), liberal on the sources. A value-level check: a wrong figure that equals another in the results passes.

## Built: pending actions, the nightly close and vendor mail

Pattern 181 (`docs/TOOL_PATTERNS.md`) has the reasoning and the gaps. In short:

| Piece | Where | What it does |
|---|---|---|
| Pending actions | `postgres-init/40-finance-actions.sql`, `action_tools.py`, `usecases.py`, `store.py` | `post_match` and `hold_payment` each re-derive their claim from the rules, then record a row in `fin_pending_actions` once (the call id and a key built by code from the kind, the invoice and the line). Both wait for an approver and neither is auto-approvable. They record; nothing pays, posts or contacts anyone. `list_pending_actions` reads what is open. |
| The nightly close | `scripts/jobs/finance_nightly_close.py`, `make finance-close`, `skills/nightly-close/` | A system run (specs/032) for `close-YYYY-MM-DD`, yesterday by default: the month so far, invoices entered twice, at most five holds proposed on later copies, one worklist. Asks for no autonomy. |
| Vendor mail | `app/mailbox` (category `vendor_billing`), `postgres-init/41-...`, `skills/mail-vendor-bank-change/`, `scenarios/mail/` 13 | A vendor's change of bank details is routed to finance by `MAIL_ROUTES`. The watcher's checks run first (a lookalike with failed authentication is held back before any model reads it). The playbook holds the vendor's unsettled invoices and tells the controller to confirm by phone on the number already on file. No tool changes where a vendor is paid. |

To run it on a development stack: add `finance` to `SYSTEM_RUN_DOMAINS` and a finance approver role, `make finance-load`, then `make finance-close ARGS=--dry-run`.

## What the score does and does not show

The sample scores 1.00 precision and recall on every outcome. **That is a regression guard, not an accuracy claim**: the data was written by the same hand as the rules,
so it shows the rules still do what they were written to do. It says nothing about a real bank's mess. What would: a pilot that runs beside the team's manual
reconciliation for one close and counts where the two disagree. Also not covered: a statement's opening balance is not checked against the previous statement's closing (a missing whole statement goes unseen), a ledger imported without a statement is unchecked and says so nowhere yet, invoices are not tied to a month (an invoice can still change in a signed-off one), applying a credit note to an invoice or a refund to a credit (a person does, and the assistant lists both), an account argument on the tools (a line says its account when it is not `main`, but a person cannot yet ask for one account's lines), ageing and overdue (the due date is stored and shown, nothing counts days late), one payment for several invoices *with no numbers in the memo*, an invoice split
across several payments from different payers, currency conversion between invoice and payment, and fuzzy matching of memos (only vendor names are fuzzy).

## Not built yet

1. **Something that reads the table.** Nothing in this repository reads `fin_pending_actions`: a payment run that ignores it pays a held invoice, and no job posts a recorded match to an ERP. There is also no job or tool that lifts a hold.
2. **A model's behaviour beyond a first decision.** One local 7B model has been run on the first decision of 12 cases (above); no model has been run on a whole turn, a playbook or the nightly close, the hosted `chat` alias has not been run, and the classifier's choice of `vendor_billing` is scripted in the catalog replay, not measured. Nothing in code yet stops a model choosing a period the person never named: the schema and the prompt say not to, and that is all.
3. **A real ERP and bank feed.** The ledger is loaded from the seeded month by an operator script.
4. **A pilot** that runs beside a team's manual reconciliation for one close and counts where the two disagree.
