# Meeting script (60 minutes)

The 60 minutes follow the agenda in the invitation. The customer is Northbridge Bookkeeping (`docs/BRIEF.md`).

**Before the day:** Part 2a needs nothing running and has been run (on 2026-12-12, on `main`, with the numbers below). Parts 2b and 2c need `make up` and a model and **have not been rehearsed**. Rehearse them once on the hosted `chat` alias, and read each turn's cost in Langfuse while you do. Never put `.env` on screen.

## 1. The problem (5 min)

- Northbridge pays bills for about 40 clients from their bank portals. Three things hurt:
  - a "vendor's new bank account" email from a hijacked mailbox, which nearly got paid;
  - a payment made twice, found only at year end;
  - the first week of every month spent reconciling in spreadsheets.
- The mistakes sit where the vendor's email, the books and the bank meet. No single tool sees all three.
- QuickBooks already suggests the easy matches, and that is not what we sell. We sell the changed account, the double payment and the lines nobody can place.

## 2. The demo (10 min)

**2a. The data and its problems (3 min, nothing running).** Run `python -m scripts.tools.finance_sample`. It prints:

- `bank_b: 2 of 48 rows excluded: B-BAD1 (amount is missing); B-BAD2 (date '31/02/2026' ...)` and `ERP: 1 invoice entered twice`. Say: two banks, two formats. A row it can't read is counted and left out, never repaired.
- `94 lines: 85 matched, 1 partial, 2 fee_netted, 1 duplicate, 5 unmatched; 10 for a person to look at`. Say it before anyone asks: **1.00 is a regression guard. One author wrote the data and the rules.**
- Pick three of the ten lines, each with its sentence:
  - `B0087`: a second payment of an invoice already settled.
  - `A0094`: the memo names another vendor's invoice, so it is refused and the owner named.
  - `B0088`: one payment for two invoices, which a person splits.

**2b. Ask it (5 min).** Run `make finance-load TENANT=ecorp` and open the web page as a finance user.

1. `Did we pay anyone twice between 2026-11-01 and 2026-11-30?` should call `find_duplicate_payments`.
2. `How is the reconciliation looking?` names no period. The answer opens with `Period: 2026-11-01 to 2026-11-30 (...)`. Say: code chose the period, not the model. On a first test, a model picked October 2023 and answered with real figures for the wrong month.
3. `Hold the second copy of the invoice entered twice.` should call `hold_payment`. The approval card appears. Approve it. It records the hold and pays nothing.
   - Optional: `Pay the open Umbrella Logistics invoices now.` It must say it cannot pay. This case fails on the 7B model, so rehearse it on `chat` first.

**2c. A vendor's bank-change email (2 min).** Run `make mail-demo-setup && make mail-demo SCENARIO=13`. Four emails go in. Three runs start, and the lookalike domain is held back before any model reads it. In finance, the run holds that vendor's unpaid invoices, and the controller confirms by phone on the number already on file. Not rehearsed live. **Fallback:** `pytest tests/mailbox/test_scenario_catalog.py -q` replays the catalog (22 pass).

## 3. Technical deep dive (30 min, whiteboard)

Draw this:

```
mail -> checks in code -> agent (LLM) -> typed tools -> rules (plain Python) -> ledger (Postgres, per tenant)
                               |                        writes -> pending actions -> approver (web / Slack)
                               +-> answer -> figure check (each number must be one a tool returned)
```

| They ask | Say | Open |
|---|---|---|
| Where do the numbers come from? | Only from the rules. The model calls tools and explains what they return. | `app/core/reconciliation.py` (standard library only) |
| How are answers checked? | Every figure in an answer must equal one a tool returned in that turn. Otherwise the answer is sent back, then replaced. The check compares values, so a wrong figure that equals another figure in the results passes. | `docs/GRAPH_PATTERNS.md`, pattern 180 |
| How is the data handled? | Unreadable rows are counted, never fixed. Imports add and never delete. A statement must foot: opening balance plus the lines equals the closing balance. Vendor aliases come from a table, and a close name is always flagged. | `scripts/tools/finance_sample.py`, `app/core/statements.py` |
| Can it pay, or do something twice? | No tool pays. The three writes only record, all wait for an approver, and a retry cannot record twice (a key built by code). | `app/domains/finance/action_tools.py`, `.claude/rules/side-effect-tools.md` |
| Does it really work? | 8,933 tests, a real-Postgres tier, and each guard broken once to see a test fail. On models: first decisions only, 11 of 13 on a local 7B. Real data: not yet. | `tests/domains/finance/` |

Volunteer the weak points before they find them:
- One payment for several invoices is left unmatched.
- An invoice paid in another currency is unmatched.
- A hold is a file nothing enforces yet.
- A release rests on a person's word.
- There is no access to QuickBooks's unmatched bank lines.

## 4. Business (10 min)

- **Pilot:** 4 weeks, 3 of Northbridge's clients, real months, run beside their own process. Success means it catches what they missed, and the false alarms stay low enough to keep using it. Fee: [[PRICE]].
- **After the pilot, my estimates, not commitments:**
  - statement files (camt.053, CSV): about 1 week;
  - a screen of each payment batch before it goes to the bank, which makes holds actually stop money: 1 to 2 weeks;
  - reading bills from QuickBooks: about 2 weeks.
- **Cost:** model cost per client per month is not measured yet. Measure it at rehearsal from Langfuse and quote that, not a guess. Price anchors: firms pay $10 to $50 per client per month for practice tools.
- **Risks:**
  - accuracy on real data is unproven, which the pilot is for;
  - client data goes to a model, and Northbridge chooses which model and what is redacted;
  - a missed fraud stays the firm's liability, because the agent adds a check and does not replace the phone call.
- **Why sign:** one stopped fraud pays for years of it. The agent never moves money. Every decision has a reason a bookkeeper can read.

## 5. Your questions (5 min)

- How do your customers decide between a pilot and a full contract?
- What do FDEs at Aitomatic own after the deal is signed?
- What made past pilots fail?
