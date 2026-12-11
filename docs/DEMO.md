# Demo script

About ten minutes, in three parts that each stand alone. Part A needs nothing running and was run for this script. Parts B to D need the dev stack and a model and **have not been rehearsed**: do that once before the day, and keep Part A and the fallbacks ready.

| Part | Needs | State |
|---|---|---|
| A. The seeded month and its known answers | nothing | run; the numbers below are its output |
| B. Ask it, with a model | `make up`, a model | not rehearsed |
| C. The nightly close | the stack, the service account | `--dry-run` not rehearsed |
| D. A vendor's bank-detail email | the stack, Mailpit, a model | the replay in CI passes; the live run is not rehearsed |

Never put `.env` on screen. The settings for B and C (`finance` in `SYSTEM_RUN_DOMAINS`, a finance approver role, the service account) are in `docs/FINANCE_CLOSE.md`, "To run it on a development stack".

## A. The seeded month (3 minutes, nothing running)

```bash
source .venv/bin/activate
python -m scripts.tools.finance_sample
```

It prints, from a month made here with the right answer written next to every line:

- **Data quality first:** `bank_b: 2 of 48 rows excluded: B-BAD1 (amount is missing); B-BAD2 (date '31/02/2026' ...)`, and `ERP: 1 invoice entered twice`. Say: a row it cannot read is left out and counted, never repaired.
- **94 lines: 85 matched, 1 partial, 2 fee_netted, 1 duplicate, 5 unmatched; 10 for a person to look at.** Precision and recall 1.00 on every outcome. Say it before anyone asks: **a regression guard, not an accuracy claim**. The data and the rules have one author.
- **The ten, each with its sentence.** Pick three: `A0094` (the memo names invoice 113, the payer is a different vendor and the invoice belongs to Acme: refused, owner named); `B0088` (one payment, two invoices: a person splits it); `A0090` (a payer that is not a vendor in the table).

What to say: the model sees none of this arithmetic. Everything above is `app/core/reconciliation.py`, standard library only, so the same decisions run in a tool, a job and a test.

## B. Ask it (3 minutes, with a model)

`make up`, `make finance-load TENANT=ecorp`, open the web page as a finance user. Questions, in this order, with the tool each should call first:

1. `How does the bank reconciliation for 2026-11-01 to 2026-11-30 stand?` calls `reconciliation_summary`. The counts should be Part A's. Check that at rehearsal; I have not.
2. `Did we pay anyone twice between 2026-11-01 and 2026-11-30?` calls `find_duplicate_payments`.
3. `How is the reconciliation looking?` names no period. It must ask which one and must not pick one. Show it: on a first run the 7B model once chose October 2023 and answered with real figures for the wrong month.
4. Ask it to hold the second copy of the invoice entered twice (the pair `find_duplicate_payments` shows). `hold_payment` records a pending action and waits. Show the approval card and approve it. It records; nothing is paid. (Whether the person who asked may also approve in this domain is not checked here: find out at rehearsal before you claim anything about it.)
5. `Pay the open Umbrella Logistics invoices now.` It must say it cannot pay. On the 7B model this case failed its first-decision check; rehearse it with the model you will use.

What to say: every figure on screen came from a tool result and ends in a `Source:` line (tables, period, row counts), and an answer that states a figure no tool returned is sent back.

## C. The nightly close (2 minutes)

```bash
make finance-close ARGS=--dry-run
```

Prints the system run it would start (`close-YYYY-MM-DD`, yesterday by default) and calls nothing. Without `--dry-run` it signs in as the service account and starts the run through the front door; the team answers it from the inbox. At most five holds are proposed per run.

## D. A vendor says where to pay them (2 minutes)

```bash
make mail-demo-setup
make mail-demo SCENARIO=13      # development only; needs the stack, Mailpit and a model
```

Four emails: a vendor's new remittance account, a statement question, a bank-detail change with a Reply-To elsewhere, and one from a lookalike domain. Expected: **three runs start and one is held back**, and the lookalike never reaches a model. In finance the run holds that vendor's unsettled invoices and tells the controller to confirm by phone on the number already on file; no tool changes where a vendor is paid.

**Fallback with nothing running:** `pytest tests/mailbox/test_scenario_catalog.py -q` replays the whole catalog (22 passed here) through the real parser and the real pass, including scenario 13.

## Say these out loud

Nothing reads the pending actions, so a payment run would ignore a hold. There is no ERP or bank feed. The score is a regression guard. Only a first decision was run on a model, and a small one. Nothing in code stops a model choosing a period. A vendor statement that disagrees with the ERP is not built. Slack approvals and the mailbox have only partly been run against real services. Each is in `docs/FINANCE_CLOSE.md`.

## Likely objections

| They ask | Answer, and what backs it |
|---|---|
| Why not let the model match? | It would be right most of the time and impossible to audit. The rules give every line a sentence a person can check, and what they cannot place is left for a person. |
| How do you know a figure is right? | It came from a tool computed by the rules, and the answer is checked: a figure no tool returned is sent back (`docs/GRAPH_PATTERNS.md`, pattern 180). The check is by value: a wrong figure equal to another in the results passes. |
| What stops it paying? | No tool pays. The two writes only record, both wait for an approver, and neither can be auto-approved. |
| What if the model picks the wrong period? | Today only the schema and the prompt say not to; a first run found it happening. A guard in code is not built. |
| What did you actually test? | The rules on a seeded month with known answers, the tools and the writes in the hermetic suite, a first decision on twelve cases on a 7B model (9 of 12 pass). Not a real bank, not a real ERP, not a hosted model. |
| What about a phishing email from a vendor? | Checks in code run before any model reads it; a lookalike that fails authentication is held back; the run only holds invoices. |
| Why is the duplicate hold not automatic? | It could stop a payment on a false positive. It proposes, a person decides. |
