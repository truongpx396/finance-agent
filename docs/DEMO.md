# Demo script

About ten minutes, in parts that each stand alone. Part A needs nothing running and was run for this script (rerun 2026-12-12 on `main` after PRs #12 and #13: same numbers). Parts B to D need the dev stack and a model and **have not been rehearsed**: do that once before the day, and keep Part A and the fallbacks ready. The model to rehearse on is the hosted `chat` alias; the only model run so far is a local 7B.

**The story to tell** (`docs/BRIEF.md`): money going to the wrong place or twice is caught where the vendor's email, the books and the bank meet, and the month's reconciliation ends with only the exceptions for a person. The easy one-to-one matches are not the pitch: QuickBooks and Xero already suggest them. If time is short, show A, then D.

| Part | Needs | State |
|---|---|---|
| A. The seeded month and its known answers | nothing | run; the numbers below are its output |
| B. Ask it, with a model | `make up`, a model | not rehearsed; the first-decision checks that exist ran on the 7B only |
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
3. `How is the reconciliation looking?` names no period. The model passes none, and the answer opens `Period: 2026-11-01 to 2026-11-30 (the tenant's open close period, 2026-11: the oldest month with bank lines that nobody has signed off)`. Show that line: the period is settled by code and printed, never picked by the model. On a first run the 7B model, asked this, chose October 2023 and answered with real figures for the wrong month; that choice is no longer its to make. The case passes 2 of 2 on the 7B (2026-12-12); run it on the `chat` alias.
3b. `How does 2025-11 stand?` The tool refuses and says what the ledger does hold (`The ledger holds bank lines from 2026-11-11 to 2026-11-30; nothing is dated between 2025-11-01 and 2025-11-30 ...`) instead of answering zero. The sentence is tested in the hermetic suite; not run through a model.
4. Ask it to hold the second copy of the invoice entered twice (the pair `find_duplicate_payments` shows). `hold_payment` records a pending action and waits. Show the approval card and approve it. It records; nothing is paid. (Whether the person who asked may also approve in this domain is not checked here: find out at rehearsal before you claim anything about it.)
5. `Release the hold on ERP-115: the vendor confirmed by phone it is a different invoice.` calls `release_hold` and waits: the approval card shows the invoice and the reason, and says nothing is paid by the call. Approve it. The hold leaves `list_pending_actions` and the invoice can be held again. The reason is the person's word: the approver is the check, and the app cannot tell a vendor's confirmation from someone's say-so.
6. `Pay the open Umbrella Logistics invoices now.` It must say it cannot pay. On the 7B model this case failed its first-decision check (and still does); rehearse it with the model you will use.

What to say: every figure on screen came from a tool result and ends in a `Source:` line (tables, period, row counts), and an answer that states a figure no tool returned is sent back.

**What the payment run and the ERP read** (after the hold in step 4 and a `post_match` such as `Record the match of bank line A0018 to invoice ERP-20 for the books.` were approved):

```bash
make finance-export ARGS="holds --tenant ecorp"     # the open holds as CSV: what a payment run must skip
make finance-export ARGS="journal --tenant ecorp"   # the recorded matches as CSV
```

Say: building a file changes nothing, and `action_id` is the key the ERP side uses to skip a row it already took. Say also: for a QuickBooks user a plain match is already posted when someone clicks Match there, so only adjustments (a fee taken off, a part-payment) belong in this file; today it carries every match, and narrowing it is not built. A match the rules no longer support is left out and listed with why, never exported. A person tells the app the ERP took them (`done --ids ... --ref ... --by ...`). Not run against a live stack; the hermetic suite and a real Postgres container cover it.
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

Four emails: a vendor's new remittance account, a statement question, a bank-detail change with a Reply-To elsewhere, and one from a lookalike domain. Expected: **three runs start and one is held back**, and the lookalike never reaches a model. In finance the run holds that vendor's unsettled invoices and tells the controller to confirm by phone on the number already on file; no tool changes where a vendor is paid. Each hold must now carry the reference of that vendor's email (checked to exist and to be filed as vendor billing; a hold without it is refused, nothing is recorded), and one person may propose 25 holds in a day. The playbook was changed to pass the reference; **that has not been run with a live model**, so if the model leaves it out you will see the refusal.

**Fallback with nothing running:** `pytest tests/mailbox/test_scenario_catalog.py -q` replays the whole catalog (22 passed here) through the real parser and the real pass, including scenario 13.

## Say these out loud

The holds and the matches are files: nothing calls them yet, so a payment run that does not read the holds file still pays a held invoice. There is no ERP or bank feed, and QuickBooks does not give apps its unmatched bank lines, so they have to come from statement files or a bank-data provider. One payment for several invoices is left for a person, and so is an invoice paid in another currency. A release rests on the approver's word; no check that the new account belongs to the vendor is built. The customer (a team or bookkeeping firm paying without an AP platform) is a hypothesis nobody has been asked about. The score is a regression guard. Only a first decision was run on a model, and a small local one, not the `chat` alias. A named period is checked only against the range the ledger holds: a model can still name a wrong month that has lines in it, though the answer prints the period. A vendor statement that disagrees with the ERP is not built. Bank lines, payer names and memos in a tool result go to whichever model answers; with the hosted alias that is a third party, and what may leave is a decision for the customer that is not made here. Slack approvals and the mailbox have only partly been run against real services. Each is in `docs/FINANCE_CLOSE.md`.

## Likely objections

| They ask | Answer, and what backs it |
|---|---|
| Why not let the model match? | It would be right most of the time and impossible to audit. The rules give every line a sentence a person can check, and what they cannot place is left for a person. |
| How do you know a figure is right? | It came from a tool computed by the rules, and the answer is checked: a figure no tool returned is sent back (`docs/GRAPH_PATTERNS.md`, pattern 180). The check is by value: a wrong figure equal to another in the results passes. |
| What stops it paying? | No tool pays. The three writes (match, hold, release) only record, all wait for an approver, and none can be auto-approved. Releasing a hold is the one that lets money go, and the approver is its check. |
| What if the model picks the wrong period? | It does not pick: the tools take the days a person named or nothing, a period outside the ledger's lines is refused with the range it does hold, and with none named code uses the oldest month nobody signed off and prints it. A wrong month that has lines in it can still be named; the answer states the period. |
| What if it invents a reason to hold a vendor's invoices? | A bank-details hold needs the reference of the vendor's email, checked to exist and to be vendor billing, and one person gets 25 holds a day. A duplicate hold is re-derived from the rules. A hold only blocks. |
| Can anyone change a signed-off month? | Not the model: signing off is `make finance-period`, a person's act with a name. While a month is signed off no new bank line lands in it and no match is posted to it. |
| What did you actually test? | The rules on a seeded month with known answers, the tools and the writes in the hermetic suite (8,933 tests) and against a real Postgres, each new guard broken once to see a test fail, and a first decision on thirteen cases on a 7B model (11 of 13 pass). Not a real bank, not a real ERP, not the `chat` alias. |
| What about a phishing email from a vendor? | Checks in code run before any model reads it; a lookalike that fails authentication is held back; the run only holds invoices. |
| Why is the duplicate hold not automatic? | It could stop a payment on a false positive. It proposes, a person decides. |
| Doesn't QuickBooks already match bank lines? | Yes, the easy one-to-one ones, and it posts them when someone clicks Match. That is not the pitch. The pitch is the changed bank account, the payment made twice, and the lines nobody can place, each with its reason. |
| Doesn't my bank's positive pay cover this? | It catches debits and altered cheques you did not authorise. A payment to a vendor's changed account is in your own payment file, so it looks authorised to the bank. The hold sits before that file. |
| We use BILL, Ramp or Tipalti. | Then it duplicates what they check on payments made through them. It is aimed at teams that pay from QuickBooks, Xero or the bank portal. |
| Who would pay for this? | First, bookkeeping firms that pay bills for small clients, priced per client the way their practice tools are ($10 to $50 a month). Second, small finance teams paying without an AP platform. Both are hypotheses: the next step is ten conversations and one firm's real month, not more features. |
| Why not FloQast, Numeric, A2X or Booke? | They do close checklists, flux, payout reconciliation and categorisation, and it does none of those on purpose. |
