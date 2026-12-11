---
name: month-end-reconciliation
description: Work a month's bank reconciliation into a worklist for the accountant and the controller. Use for "month-end close", "reconcile November", "what is left to match", "give me the close worklist".
---

# Month-end reconciliation

A worklist reports. It does not post, clear or hold anything on its own: a match or a hold is proposed only when the person asks for it after reading the worklist.

1. Ask which period (first and last day) if the person did not say. Do not assume the current month.
2. Call `reconciliation_summary` once for the period. Give the counts and the amount in unmatched and duplicate lines exactly as returned, and the number of rows excluded.
3. Call `list_exceptions` with kind `unmatched`, then once with kind `review`. Group what you find under these headings, each line with its id, amount and the tool's reason:
   - **Cannot be placed**: unmatched lines, and what a person would need to place each one (an invoice number, a remittance advice, which of two invoices).
   - **Part-payments and fees netted**: the amount still owed, or the amount netted off.
   - **Matched but worth a look**: a vendor name that was only close to one in the table.
4. Call `find_duplicate_payments` for the same period. Report each payment made twice with the first payment, and the invoices entered twice in the ERP.
5. End with **Needs a person's decision**: at most five suggestions, each naming who decides (the accountant, or the controller for anything that changes the books). Say plainly that nothing has been posted.
