# Brief: a payment-control agent for a bookkeeping firm

Repo: https://github.com/truongpx396/finance-agent · how to run the demo: README, "Run the demo".

## The customer and their problem

**Northbridge Bookkeeping** (fictional): 15 people, about 120 small-business clients on QuickBooks Online or Xero. It pays bills for about 40 of those clients from their bank portals.

- **Money going to the wrong place.** Last quarter a client nearly paid a "vendor's new bank account" email that came from a hijacked mailbox. The bank's positive pay would not have stopped it, because the payment was in the client's own file.
- **Money going twice.** A duplicate payment was found only at year end. QuickBooks warns only when the same vendor's bill number repeats exactly.
- **The first week of every month goes on reconciliation.** QuickBooks suggests the easy matches. Bookkeepers work the rest in spreadsheets: a fee taken off, a part-payment, one payment for two invoices, a payer who is not the vendor.

**Who uses it:** bookkeepers, every day and at month end. A partner approves every hold and release.

**Why they haven't signed:**
- Client data would go to a hosted AI model.
- They doubt AI near money: "will it make up numbers?"
- "QuickBooks already matches."
- The cost per client has to fit inside the fees clients already pay.

## Why I chose this problem

[[YOUR REASON: your own connection to finance or bookkeeping work, in one or two sentences.]] The problem also fits an agent well:
- The expensive mistakes sit between three places no one tool sees: the vendor's email, the books and the bank.
- The arithmetic must be exact, which shows where a language model belongs and where it does not.

## What the agent does, and the rule behind it

**The model never produces or changes a number. Plain code does, and anything the code cannot place goes to a person.**

The agent:
- Matches bank lines to invoices with readable rules. Each decision comes with one sentence that justifies it.
- Flags invoices entered twice and payments made twice.
- Turns a vendor's bank-change email into a payment hold that a person must release.
- Answers questions about the month.

An answer may state only figures a tool returned. Every write waits for an approver, and none pays, posts or contacts anyone.

**The data has real problems, and the agent handles each:** two banks in different formats; rows it cannot read (a missing amount, a date of 31 February), which are left out and counted, never repaired; one vendor spelled three ways; an invoice entered twice; a memo naming another vendor's invoice, which is refused and the owner named. The data is synthetic: a seeded month of 94 bank lines with the right answer written for every line.

## The two people in the room, and what each cares about

| | Cares about | What I'll show |
|---|---|---|
| **Managing partner** (owns the budget) | Cost per client, time to roll out, liability if it misses a fraud, what clients will think | A 4-week pilot on 3 clients' real months, success measured against their own process, a fee of [[PRICE]], and holds that stop a payment without ever making one |
| **Systems lead** (technical expert) | Where the numbers come from, how answers are checked, what happens to client data, whether it really works | The rules in plain code, the check on every figure an answer states, approvals and exactly-once writes, tests, and the limits below |

## Main objections, and honest answers

- **"Will it make up numbers?"** It can't state a figure no tool returned: the answer is sent back. The rules are plain code anyone can read.
- **"QuickBooks already matches."** Yes, the easy matches. The agent is for the changed bank account, the payment made twice, and the lines no one can place.
- **"Our clients' data."** Bank lines go to whichever model answers. Which model, and what is redacted first, is Northbridge's decision, made before the pilot.
- **"Does it work on real data?"** Not shown yet. That is what the pilot measures.

## Assumptions and limitations

- **Accuracy is not proven.** The 1.00 score on the seeded month is a regression guard, not an accuracy claim: one author wrote both the data and the rules.
- **No live connections yet.** There is no bank feed or QuickBooks link, and an operator script loads the data. QuickBooks gives apps no access to its unmatched bank lines, so those must come from statement files or a bank-data provider.
- **A hold doesn't yet stop a payment by itself.** It is a file a payment run must read. A release rests on the approver's word, because checking who owns the new account is not built.
- **Some lines still go to a person:** one payment for several invoices, and an invoice paid in another currency.
- **Model testing has been minimal.** Only the model's first decision was tested, on a small local model (11 of 13 cases pass). The hosted model planned for production has not been run.
- **Built on my own runtime.** The agent sits on an agent runtime from my side project (approvals, exactly-once writes, tracing). The finance domain is new for this exercise (docs/ORIGIN.md).
