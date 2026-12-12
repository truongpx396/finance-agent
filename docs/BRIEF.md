# Finance agent: brief

It stops money going to the wrong place or going twice, and it finishes the month's bank reconciliation with only the exceptions left for a person. It is built as a finance domain on an agent runtime that already has approvals by role, exactly-once writes, system runs and tracing. This is not a platform pitch: it says what the agent does, where it fits beside what teams already use, what shows it works, and what it does not do yet.

## The problem it is aimed at

The costly mistakes happen between three places that never see each other. The vendor's email says where to pay. The books say what is owed. The bank shows what actually left.

- **A changed bank account.** A real vendor's mailbox is taken over and asks to be paid somewhere new. About three in four organisations were hit by business email compromise in 2025 ([AFP survey, via Corpay](https://www.corpay.com/pt/resources/blog/business-email-compromise-ap)). A bank's positive pay does not catch this, because the payment file already lists the new account as authorised ([Corpay](https://www.corpay.com/es-419/resources/blog/positive-pay)). A change can also be verified while a payment built the day before still goes to the new account ([Corpay](https://www.corpay.com/en-SG/resources/blog/vendor-verification-banking-validation)).
- **Paying twice.** Benchmarks put duplicate and erroneous payments at 0.8–2% of disbursements, a range that also counts wrong-amount and wrong-vendor payments ([CFO.com, citing APQC](https://www.cfo.com/accounting-tax/2020/03/metric-of-the-month-detect-and-prevent-duplicate-or-erroneous-payments/)). QuickBooks warns only when the same vendor gets the same bill number twice ([community](https://quickbooks.intuit.com/community/other-questions-9/warn-about-duplicate-bill-numbers-from-same-vendor-not-working-375015)).
- **The lines no tool places.** One payment for several invoices, a fee taken off, a payer who is not the vendor. These are the cases accountants still handle by hand.

## Who would use it and pay for it

These customers are hypotheses. Nobody in them has been asked yet.

| | Who uses it | Who pays | Why |
|---|---|---|---|
| **First: bookkeeping and accounting firms** that keep the books and pay bills for small clients | The bookkeeper | The firm owner, who bundles it into the client's monthly fee | One bookkeeper looks after 25 to 90 clients ([Pulse](https://pulserevops.com/knowledge/tk639)), so nobody knows every vendor. More than half of small firms run their close on spreadsheets and email ([Financial Cents](https://financial-cents.com/resources/guides/2026-bookkeeping-firm-tech-stack-report/)). The runtime is already multi-tenant: one tenant per client. |
| **Second: small and lower-mid-size companies** with an owner, a controller or a team of one to three, paying from QuickBooks, Xero or the bank portal | The controller | The owner or CFO | More than half of BILL's small customers did AP by hand before buying it ([BILL survey](https://keyt.com/stacker-small-business/2026/11/23/accounts-payable-and-ar-automation-for-smbs-what-893-finance-teams-report/)). One bank-change fraud is money gone. |

It is not for a company that pays everything through an AP platform such as BILL, Ramp or Tipalti, which already check duplicates and bank changes on their own payments. It is not for a business where the owner knows every bill, and it is not for an enterprise, where BlackLine and HighRadius already serve.

**What they already use, and how this agent sits beside it:**

| Need | What they use | This agent |
|---|---|---|
| The books | QuickBooks Online, Xero | Reads bills and vendors from them (not built). |
| Bank data | The bank portal, statement files | Imports statements that must foot. camt.053, MT940 and bank-data providers are not built. |
| Paying bills | The bank portal, the books' own bill pay, BILL or Melio | Would screen the payment batch before it is sent (not built). |
| Bank-side fraud tools | Positive pay, ACH debit blocks, dual approval | Complements them: they cannot see a vendor's changed account. |
| Receipts, categorisation, close tracking | Dext, Hubdoc, Booke; Financial Cents, Karbon, TaxDome | Leaves them alone. |

**Price anchors, not a tested price:** practice tools for firms cost $10 to $50 per client per month ([Financial Cents](https://financial-cents.com/resources/articles/cost-of-accounting-practice-management-software/)). BILL lists $49 to $89 per user per month, plus payment fees ([BILL](https://bill.com/pricing)).

## The rule it is built around

**The model never produces or changes a number. Deterministic code does, and whatever the code cannot place is left for a person.**

- Matching is plain code with no dependencies (`app/core/reconciliation.py`). It tries the exact invoice number first, then amount and vendor, then a close-name fallback that is always flagged for review. There are five outcomes (matched, part-payment, fee netted off, duplicate, unmatched), and each comes with the sentence that justifies it.
- The model calls typed tools and explains what they return. An answer may state only figures a tool returned in that turn. An invented, summed or rounded figure is sent back, and if it persists the answer is replaced.
- A row the bank sent that cannot be read is left out and counted ("2 of 48 rows excluded: B-BAD1 (amount is missing)"). It is never repaired.

## What exists

| | |
|---|---|
| Bank-detail emails | Checks in code run first: a lookalike domain that fails authentication is held back before any model reads it. The playbook holds that vendor's unsettled invoices and tells the controller to confirm by phone, on the number already on file. A hold for changed bank details must name the vendor's email, and one person may propose 25 holds a day. No tool changes where a vendor is paid. |
| Duplicates | Invoices entered twice in the books, and payments that left the bank twice. A hold is proposed on the later copy, and a person decides. |
| Three writes, all of which only record | `post_match`, `hold_payment` and `release_hold` each record a pending action once, under a key built by code, and wait for an approver. None can be auto-approved. Nothing pays, posts to an ERP or contacts a vendor. |
| Reconciliation | Four read-only tools: summary, exceptions, duplicate payments and vendor position. Each answer ends in a `Source:` line. The period is settled by code and printed in every answer. |
| A ledger that can hold a real month | 26 currencies, money in as well as out, credit notes, accounts and invoice dates. An import adds and never deletes. A bank statement is accepted only if its lines explain its opening and closing balance (the same test a camt.053 file is built for). |
| Nightly run | One system run per day covering the month so far: invoices entered twice, at most five holds proposed, one worklist. |
| Files out | The open holds as a CSV, and the recorded matches as a CSV. |
| Seeded month with known answers | 94 bank lines over two banks and three currencies: 85 matched, 1 part-payment, 2 fee netted, 1 duplicate, 5 unmatched, and 10 lines for a person to look at. |

## Where it fits, and what it does not compete on

| Already done well elsewhere | So this agent |
|---|---|
| Suggesting the easy one-to-one bank matches: QuickBooks and Xero do it inside the books | Does it only as the base. It is not the pitch. |
| Posting a match: QuickBooks records the entry when someone clicks Match | Should send only adjustments (fees, part-payments). The matches file today carries every match, and narrowing it is not built. |
| Categorising transactions (Booke, Docyt, Zeni and others), payout reconciliation for Stripe or Shopify (A2X, Synder, Webgility, from about $29 a month), and close checklists (FloQast, Numeric, Financial Cents) | Leaves them alone. |
| Asking questions about the books: Intuit and Xero publish their own MCP servers | Is not a reason to buy on its own. The reason is the controls. |
| Duplicate and bank-change checks inside an AP platform | Covers teams that do not pay through one. |

## What shows it

- **Precision and recall are 1.00 on all five outcomes on the seeded month.** That is a regression guard, not an accuracy claim: the data was written by the same hand as the rules. What would show accuracy is one real, anonymised year: how many lines it settles, how many duplicates it finds, and how many lines are one payment for several invoices.
- **A first run against a model** (13 cases, first decision only, one local 7B model): 11 of 13 pass every run. The first run found the model choosing a period nobody named (October 2023) and answering with real figures for the wrong month. That choice now belongs to code. **The model the team will use is the hosted `chat` alias, and it has not been run.**
- The repo's own tests pass: 8,933 in the main suite, plus the billing package's tests and a real-Postgres tier. Each new guard was broken once to see a test fail.

## What it does not do yet

1. **No bank feed and no ERP.** An operator script loads the ledger. QuickBooks does not give apps its unmatched "For review" bank lines ([Intuit developer forum](https://help.developer.intuit.com/s/question/0D5TR00001VhrZq0AJ/is-there-a-supported-api-scope-or-partner-program-to-read-or-accept-pending-bankfeed-for-review-transactions-in-qbo-if-not-are-bank-rules-with-autoadd-the-recommended-mechanism-for-automating-recurring-merchant-categorization-on-our-own-file)), so bank lines have to come from statement files or a bank-data provider, not from QuickBooks.
2. **A hold protects nothing until the payment run reads it.** The holds file exists, but nothing calls it.
3. **A release rests on a person's word.** Checking that the new account really belongs to the vendor, using bank account-ownership data, is not built.
4. **One payment for several invoices is left unmatched.** This is the case where the market is weakest. Proposing a match only when exactly one combination of open invoices adds up would keep it deterministic. It is not built.
5. **An invoice paid in another currency is always unmatched**, because amounts are never converted.
6. **Only a first decision has been run on a model**, and on a small local one.
7. **Slack approvals and the mailbox watcher have only partly been run against real services.** So far they have run against fakes and a local mail sink.

## What leaves the building

A tool result carries bank lines (amounts, payer names and memos) and vendor names, and it goes to whichever model answers. With the hosted `chat` alias that is a third party. What may be sent, or redacted first, is a decision for the customer. It is not made here, and nothing in this repository has been checked against a customer's data policy.

## Next steps, in order

1. Ten conversations, with five bookkeeping firm owners and five controllers. Ask how they verify a changed vendor account today, whether they have nearly paid one, how they catch a bill paid twice, and what they pay for now. Then one firm's real, anonymised month, run beside its own process, counting what the agent catches that they did not.
2. Bank lines from statement files (camt.053, MT940, CSV), then from a bank-data provider.
3. The holds enforced where the money leaves, and an ownership check before a release.
4. One payment for several invoices, matched only when exactly one combination fits.
5. Bills and vendors read from QuickBooks (its API or Intuit's MCP server), with only adjustments sent back.
