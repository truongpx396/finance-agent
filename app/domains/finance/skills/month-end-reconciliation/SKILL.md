---
name: month-end-reconciliation
description: Work a month's bank reconciliation into a worklist for the accountant and the controller. Use for "month-end close", "reconcile November", "what is left to match", "give me the close worklist".
---

# Month-end reconciliation

A worklist reports. It does not post, clear or hold anything on its own: a hold is proposed only when the person asks for it after reading the worklist.

1. Use the period the person gave, as the dates they gave. If they gave none, pass null for both days of every call: the tools use the tenant's open close period and print it as their first line ("Period: ..."); say which period that is. Never pick a month or a year yourself.
2. Call `reconciliation_summary` once for the period. Say first which period the tool reports. Give the counts and the amount in unmatched and duplicate lines exactly as returned, and the number of rows excluded.
3. Call `list_exceptions` with kind `unmatched`, then once with kind `review`. Group what you find under these headings, each line with its id, amount and the tool's reason:
   - **Cannot be placed**: unmatched lines, and what a person would need to place each one (an invoice number, a remittance advice, which of two invoices).
   - **Part-payments and short payments**: the amount still owed, and the reason the tool gives for the shortfall (a discount or a credit note). That reason is a hint for the person to confirm, never a settlement.
   - **Matched but worth a look**: a vendor name that was only close to one in the table.
4. Call `find_duplicate_payments` for the same period. Report each payment made twice (including a second payment with no invoice number) with the first payment, and the invoices entered twice in the ERP.
5. End with **Needs a person's decision**: at most five suggestions, each naming who decides (the accountant, or the controller for anything that changes the books). Say plainly that nothing has been posted.
