---
name: month-end-reconciliation
description: Work a month's bank reconciliation into a worklist for the accountant and the controller. Use for "month-end close", "reconcile November", "what is left to match", "give me the close worklist".
---

# Month-end reconciliation

A worklist reports. It does not post, clear or hold anything on its own: a hold is proposed only when the person asks for it after reading the worklist.

1. Use the period the person gave, as the dates they gave. If they gave none, pass null for both days of every call: the tools use the tenant's open close period and print it as their first line ("Period: ..."); say which period that is. Never pick a month or a year yourself.
2. **Read everything in ONE step, so the reads run together**, with the same period in each call: `reconciliation_summary`, `list_exceptions` with kind `unmatched`, `list_exceptions` with kind `review`, and `find_duplicate_payments`. Say first which period the tools report. Give the counts and the amount in unmatched and duplicate lines exactly as returned, and the number of rows excluded. Never add up, total or compare amounts yourself: a figure the tools did not print is not given, and amounts in two currencies are never put together.
3. Group what you find under these headings, the money most at risk first, each line with its id, amount and the tool's reason:
   - **Possibly paid twice**: each payment `find_duplicate_payments` lists, with the first payment it names, and the invoices entered twice in the ERP. "Possibly a second payment of it" stays "possibly": a person confirms with the bank before anything is recovered.
   - **Cannot be placed**: unmatched lines, and what a person would need to place each one (an invoice number, a remittance advice, which of two invoices, how a payment that is short or over several invoices is split). When the reason names a hint (invoices whose open amounts together equal the payment, or a credit note of the shortfall's size), repeat it as the tool wrote it: it is a hint for the person, never a settlement.
   - **Part-payments and short payments**: the amount still owed, and the reason the tool gives for the shortfall (a discount or a credit note). That reason is a hint for the person to confirm, never a settlement.
   - **Matched but worth a look**: a vendor name that was only close to one in the table, or a payment dated before its invoice was issued.
4. If one vendor appears in several of these, say so once and offer `vendor_position` for it; do not call it for every vendor unasked.
5. End with **Needs a person's decision**: at most five suggestions, each naming who decides (the accountant, or the controller for anything that changes the books). Say plainly that nothing has been posted.
