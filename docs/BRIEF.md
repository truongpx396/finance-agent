# Month-end close assistant: brief

A bank reconciliation, a duplicate-payment check and a close worklist for a finance team, built as a finance domain on an agent runtime that already has approvals by role, exactly-once writes, system runs and tracing. Not a platform pitch: what it does, what shows it, and what it does not do yet.

## The rule it is built around

**The model never produces or changes a number. Deterministic code does, and what the code cannot place is left for a person.**

- Matching is plain code with no dependencies (`app/core/reconciliation.py`): exact invoice number, then amount and vendor, then a close-name fallback that is always flagged for review. Five outcomes (matched, part-payment, fee netted off, duplicate, unmatched), each with the sentence that justifies it.
- The model calls typed tools and explains what they return. An answer may state only figures a tool returned in that turn; an invented, summed or rounded figure is sent back and, if it persists, the answer is replaced.
- A row the bank sent that cannot be read is left out and counted ("2 of 48 rows excluded: B-BAD1 (amount is missing)"), never repaired.

## What exists

| | |
|---|---|
| Ledger and tools | Four read-only tools (summary, exceptions, duplicate payments, vendor position), each ending in a `Source:` line with tables, period and row counts. The period is settled by code: the days a person named if the ledger has lines in them, otherwise the oldest month nobody signed off, and every answer says which. |
| A ledger that can hold a real month | 26 currencies (each with its own decimals and fee cap), money in as well as out, credit notes, accounts and invoice dates; an import that adds and never deletes, so a rerun or an overlapping export adds nothing twice. A bank statement is accepted only if its lines explain its opening and closing balance, and a month a person signed off does not change. |
| Three writes, all only record | `post_match`, `hold_payment` and `release_hold` record a pending action once (a key built by code from kind, invoice and line) and wait for an approver. A hold for changed bank details must name the vendor's email, and one person gets 25 holds a day. Nothing pays, posts to an ERP or contacts a vendor. |
| What the payment run and the ERP read | The open holds as a CSV for the payment run, and the recorded matches as a journal CSV for the ERP (each re-checked against the rules, withheld with the reason if it no longer holds). A person tells the app when the ERP took them. |
| Nightly close | A system run for `close-YYYY-MM-DD`, started once per day through the front door: the month so far, invoices entered twice, at most five holds proposed, one worklist. |
| Vendor bank-detail email | Checks in code first (a lookalike domain that fails authentication is held back before any model reads it). The playbook holds that vendor's unsettled invoices and tells the controller to confirm by phone on the number already on file. No tool changes where a vendor is paid. |
| Seeded month with known answers | 94 bank lines over two banks and three currencies: 85 matched, 1 part-payment, 2 fee netted, 1 duplicate, 5 unmatched; 10 for a person to look at. |

## What shows it

- **Precision and recall are 1.00 on all five outcomes on the seeded month. That is a regression guard, not an accuracy claim:** the data was written by the same hand as the rules. What would show accuracy is a pilot beside a team's manual close.
- **A first run against a model** (13 cases, first decision only, one local 7B model): 11 of 13 pass every run. The first run found the model choosing a period nobody named (October 2023) and answering with real figures for the wrong month; that choice now belongs to code, and the case that checks it passes. `worklist` and `cannot-pay` still fail on that model. **The model the team will use is the hosted `chat` alias, and it has not been run.**
- The repo's own tests pass (8,933 in the main suite, plus the billing package's and a real-Postgres tier); a bug fix lands with a test that fails without it. Each new guard was broken once to see a test fail.

## What it does not do yet

1. **Nothing calls the two files.** The holds and the journal exist as CSV, but a payment run that does not read the holds file still pays a held invoice, and no job posts the journal to QuickBooks.
2. **No real ERP or bank feed.** The ledger is loaded from the seeded month by an operator script.
3. **No pilot.** The score above says nothing about a real bank's mess: a payment for several invoices with no numbers in the memo, an invoice split across payers, currency conversion between invoice and payment, fuzzy memos.
4. **Only a first decision has been run on a model, and on a small local one.** A named period is checked only against the range the ledger holds, so a model can still name a wrong month that has lines in it (the answer prints the period).
5. **A vendor statement that disagrees with the ERP is not built.**
6. **Slack approvals and the mailbox watcher have only partly been run against real services** (fakes and a local mail sink so far).

## What leaves the building

A tool result carries bank lines (amounts, payer names, memos) and vendor names, and it goes to whichever model answers. With the hosted `chat` alias that is a third party. What may be sent, or redacted first, is a decision for the customer; it is not made here, and nothing in this repository has been checked against a customer's data policy.

## How it runs in production

The nightly job signs in as a service account and starts one run per day. The run reads totals through the tools and proposes holds and matches. A named approver answers each one in the web page or Slack. A retried tool call cannot record the same action twice (the call id and a key built by code). Traces share one id with Langfuse (`docs/RUNTIME_PATTERNS.md` 113).

## Next steps, named and not built

Variance and FP&A questions on the same ledger; a worklist page for the controller; a QuickBooks Online sandbox adapter: read bills and vendors in, post an approved match as a `BillPayment` and tell the app (`done`), and read the holds before a payment run.
