# Finance: the payment-control assistant

A bookkeeping firm pays bills for its clients every day. The costly mistakes are paying an account nobody confirmed (a fake "new bank details" email) and
paying an invoice twice. This agent checks payments before money leaves, screens the payment run, and reads the bank statement afterwards.

**The rule:** code computes every number and verdict; the model explains and proposes; a person approves every write. Nothing pays, posts or contacts a vendor.

QuickBooks and Xero already match the easy bank lines and close the month; this agent does neither again. Data in and out: [FINANCE_DATA.md](FINANCE_DATA.md).

## The control around a payment

| When | Check | Built? |
|---|---|---|
| Before | A vendor's bank-change email holds its unpaid invoices (`skills/mail-vendor-bank-change/`) | Yes |
| Before | An invoice entered twice: the later copy is held (`skills/daily-bank-check/`) | Yes |
| Before | Releasing a bank-change hold needs a callback, by a second person, to a number on file before the email | Next |
| At the run | The batch is screened: held or paid invoice, unknown payee, bad IBAN, changed account (`skills/payment-batch-screen/`) | Yes |
| At the run | The bank file is written with only the safe payments | Next |
| After | The statement must add up to its balances, or it is refused | Yes |
| After | Bank lines matched to invoices: paid, part-paid, paid twice, or left for a person (`skills/daily-bank-check/`) | Yes |
| After | Every payment out traced back to an approved run | Next |

## Parts

| Part | Where |
|---|---|
| Rules (pure code) | `app/domains/finance/rules/` |
| Ledger and holds | `ports.py`, `store.py`, `postgres-init/39`, `40`, `43`, `45`, `46` |
| Read tools | `reconciliation_summary`, `list_exceptions`, `find_duplicate_payments`, `vendor_position`, `screen_payment_batch`, `read_mail`, `count_similar_mail` |
| Writes (approved) | `hold_payment`, `release_hold`; `list_pending_actions` reads them |
| Jobs | `scripts/jobs/finance_nightly_close.py` (daily check), `finance_batch_screen.py`, `mail_watch.py` |
| Data in | `make finance-statement`, `make finance-invoices`, `make finance-screen accounts ...`; `make finance-load` (sample, dev only) |

Guards: an answer states only figures a tool returned (pattern 180); the period is code's (187); a statement must foot (191); an invoice file is read only
where nothing is guessed (192); a hold re-derives its claim and a bank-change hold names its email (181).

## Limits

- **Scores:** the sample month and made-up year score 1.00. That guards against regressions; it is not accuracy. `make finance-year` on a client's own year is the real test. No customer file has been read.
- **Model:** only first decisions tested, on a local 7B model (11 of 13, 2026-12-12). The prompt changed on 2026-12-13 and has not been rerun; the hosted `chat` model not at all.
- **Not built yet:** the "Next" rows above; jobs run from the host, not a container; nothing enforces a hold (the holds file is unread); no bank or QuickBooks connection; one client per workspace.
