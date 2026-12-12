---
name: nightly-close
description: The nightly bank close for one day, run by the system without anyone asking. It reconciles the month so far, finds invoices entered twice, holds the later copies so the payment run skips them, and leaves the controller one worklist. Use for the system run whose reference is close-YYYY-MM-DD.
---

# Nightly close

A nightly run reports and proposes. It posts nothing and pays nothing; every hold it proposes waits for an approver of the finance domain.

1. **The period.** The reference reads `close-YYYY-MM-DD`: the period is the first day of that month through that day. Write both dates, as YYYY-MM-DD, in every tool call.
2. **Where it stands.** Call `reconciliation_summary` once. Give the counts, the amount in unmatched and duplicate lines and the rows excluded, exactly as returned.
3. **Entered twice.** Call `find_duplicate_payments` for the period. In each group of invoices entered twice, the first listed is the original and the later ones are the copies.
4. **Already held.** Call `list_pending_actions` (it takes no arguments and lists the open holds). A copy that is already held is reported, not proposed again.
5. **Propose the holds in ONE step**: `hold_payment` with reason `likely_duplicate` for each copy not already held, at most five. Say how many were left for the next night. A hold only blocks a
   payment; a person approves each.
6. **What nobody could place.** Call `list_exceptions` with kind `unmatched`. List each line with its id, amount and the tool's reason, grouped by what a person would need to place it.
7. **End with Needs a person's decision**: at most five items, each naming who decides (the accountant, or the controller for anything that changes the books). Say plainly that nothing has been
   posted or paid.
