---
name: nightly-close
description: The nightly bank close for one day, run by the system without anyone asking. It reconciles the month so far, finds invoices entered twice, holds the later copies so the payment run skips them, and leaves the controller one worklist. Use for the system run whose reference is close-YYYY-MM-DD.
---

# Nightly close

A nightly run reports and proposes. It posts nothing and pays nothing; every hold it proposes waits for an approver of the finance domain.

1. **The period.** The reference reads `close-YYYY-MM-DD`: the period is the first day of that month through that day. Write both dates, as YYYY-MM-DD, in every tool call.
2. **Read in ONE step, so the reads run together**, with the dates from step 1: `reconciliation_summary` once, `find_duplicate_payments`, `list_exceptions` with kind `unmatched`, and `list_pending_actions` (it takes no arguments and lists the open holds).
3. **Where it stands.** Give the counts, the amount in unmatched and duplicate lines and the rows excluded, exactly as returned. Never add up or compare amounts yourself.
4. **Paid twice** first, because that money has gone: each payment `find_duplicate_payments` lists, with the first payment it names. "Possibly a second payment of it" stays "possibly". Then **entered twice**: in each group of invoices, the first listed is the original and the later ones are the copies.
5. **Already held.** A copy that is already held is reported, not proposed again. A copy whose invoice is already settled cannot be held (the tool says so): it was paid twice, so report it under paid twice.
6. **Propose the holds in ONE step**: `hold_payment` with reason `likely_duplicate` for each copy not already held and not settled, at most five. Say how many were left for the next night. A hold only blocks a
   payment; a person approves each.
7. **What nobody could place.** List each unmatched line from step 2 with its id, amount and the tool's reason, grouped by what a person would need to place it.
8. **End with Needs a person's decision**: at most five items, each naming who decides (the accountant, or the controller for anything that changes the books). Say plainly that nothing has been
   posted or paid.
