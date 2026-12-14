# Brief: a payment-control agent for a bookkeeping firm

Repo: https://github.com/truongpx396/finance-agent · what runs, in what order: [DEMO.md](DEMO.md).

## The customer and the problem

**Northbridge Bookkeeping** (fictional): 15 people, about 120 small-business clients on QuickBooks Online or Xero. It prepares vendor payments for about 40 of them.

- **Money going to the wrong place.** A client nearly paid a "vendor's new bank account" email from a hijacked mailbox. The usual attack first changes the vendor's phone, so the callback reaches the attacker.
- **Money going twice.** A duplicate payment was found at year end: the same bill, entered twice with its number written two ways.
- **No proof.** Many policies for this kind of fraud pay only if the firm phoned the vendor on a number it already had and kept a record (broker guidance, not this firm's policy: check the wording). Today nobody could show that.

Business email fraud is the second-largest reported cybercrime loss in the US: about $3.05B in 2025 across roughly 25,000 complaints ([FBI IC3, as reported](https://securityweek.com/fbi-cybercrime-losses-neared-21-billion-in-2025)), and 74% of organisations reported business email compromise in 2025 ([AFP 2026](https://www.financialprofessionals.org/publications-data-tools/reports/survey-research-economic-data/Details/payments-fraud)).

## Where it fits, and where it does not

| | What they do | The gap |
|---|---|---|
| **QuickBooks, Xero** (and their AI) | Match the easy bank lines; Xero's AI does it in beta ([reported](https://gravity.fast/blog/xero-ai-agent/)). They close the month | Each sees one company's books. Neither checks a payment before money leaves or traces it afterwards |
| **Ramp, BILL** | Flag changed bank details in payments made *through them* ([Ramp](https://support.ramp.com/bill-pay-fraud)) | A firm that pays from a bank portal has none of that |
| **Trustpair, Eftsure** | Verify payee accounts for large companies; quote-only pricing | Not sold to a 15-person firm |

This agent is **not** a better matcher. It is one check across the vendor's email, the books and the bank, for the payments a firm prepares: **before** (a bank-change email holds that vendor's invoices; releasing needs a recorded callback by a second person), **at the run** (a bank file with only the payments that passed the screen), **after** (every payment out traced to an approved run and the account it asked for, so one made around it, or sent elsewhere under the right name, is found).

## The rule, and what the model does

**The model never produces or changes a number. Plain code does, and anything the code cannot place goes to a person.** The model reads the email, sends two investigators out in parallel, searches the firm's own documents, explains and proposes. Every write waits for an approver; nothing pays, posts or contacts a vendor. A figure in an answer must be one a tool returned, and that holds for the investigators too.

## The two people in the room

| | Cares about | What I'll show |
|---|---|---|
| **Managing partner** (owns the budget) | Cost per client, time to roll out, liability if it misses a fraud, what clients will think | A 4-week pilot on 3 clients, a fee of [[PRICE]], and a record the insurer asks for: who phoned which number, when, and who lifted the hold |
| **Systems lead** (technical expert) | Where numbers come from, how answers are checked, client data, whether it works | The rules in plain code, a statement that must foot, approvals and exactly-once writes, tests, and the limits below |

## Objections

- **"Will it make up numbers?"** It cannot state a figure no tool returned; the answer is sent back.
- **"QuickBooks / Xero / Ramp already do this."** They match lines and guard their own payments. This guards the ones prepared outside them.
- **"Our clients' data."** Which model answers, and what is redacted first, is the firm's decision before the pilot. A search or a page address leaves only after a person approves it.

## Assumptions and limits

- **No real data yet.** The data is invented; no customer's file has been read. The readers ran on other people's public sample files. The pilot's first week is `--check` on a client's own files.
- **Files, not live feeds.** A person exports the statement and the ERP's bills (or drops them in a folder). No bank API, no QuickBooks connection.
- **The account a payment went to is checked only where the bank prints it.** MT940 and camt.053 do; many CSV exports do not, and the tool says how many payments it could not check.
- **No bank has accepted the file yet.** It is SEPA `pain.001`, or NACHA (credits to checking, no balancing debit) for US dollars; the NACHA one is checked against the format's own arithmetic, not a bank's portal.
- **"A second person" is the signed-in person of each conversation**, not whoever clicks approve.
- **No model has run the agent's choices** (investigators, holds, explanations); only first decisions on a small local model were tested earlier. The logic underneath is tested with no model.
- **Built on my own runtime** (approvals, exactly-once writes, tracing). The finance domain is new for this exercise ([ORIGIN.md](ORIGIN.md)).

[[YOUR REASON: your own connection to finance or bookkeeping work, in one or two sentences.]]
