# Brief: a payment-control agent for a bookkeeping firm

Repo: https://github.com/truongpx396/finance-agent · demo: [DEMO.md](DEMO.md) · sources and competitor comparison: [BRIEF_SOURCES.md](BRIEF_SOURCES.md)

## The prospect

**Northbridge Bookkeeping** (fictional): 15 people, about 120 small-business clients on QuickBooks Online or Xero; it prepares vendor payments for about 40 of them. **Users:** the bookkeepers who prepare payments and phone vendors, the controller who approves each hold and release, and the managing partner who reads the record.

## The problem

- **Wrong account.** A client nearly paid a "new bank account" email from a hijacked vendor mailbox. The usual attack first changes the vendor's phone, so the callback reaches the attacker. Business email fraud is the second-largest reported US cybercrime loss: about $3.05B in 2025.
- **Paid twice.** A duplicate found at year end: one bill entered twice, its number written two ways (`INV-5001`, `5001`).
- **No proof.** Many policies pay only if the firm phoned a number it already had and kept a record (check the wording); an appeals court refused an accounting firm's $99,000 claim on fake emails. Today nobody could show it.

## Why I chose it

The loss is measured, so a buyer can price it. The control is checkable (a call was recorded or not, a payment traced or not), so claims can be tested, not argued. And it needs an agent that never invents a number: every figure is code's.

[[YOUR REASON: your own connection to finance or bookkeeping work, in one or two sentences.]]

## What it is, and is not

**One job: before a client's money leaves, make sure it goes to the right account, once, and keep the proof.** **Before:** a bank-change email holds that vendor's invoices until a callback to a number the firm already had is recorded and a second person lifts it. **At the run:** a bank file with only the payments that passed the screen. **After:** every payment out traced to an approved run and the account it asked for.
**Not** a bookkeeping or matching tool, **not** a payer (nothing pays, posts or contacts a vendor), **not** a replacement for the person who phones. The model proposes, code produces every number, a person approves every write.

## The two people in the room

| | Cares about | What I'll show |
|---|---|---|
| **Managing partner** (budget) | Cost per client, time to roll out, liability, what clients think | A 4-week pilot on 3 clients for [[PRICE]], and a one-page record per hold for the insurer |
| **Systems lead** (technical) | Where numbers come from, how answers are checked, client data | Rules in plain code, a statement that must foot, approvals, exactly-once writes, tests, and the limits below |

## Why they have not signed

| Worry | Answer |
|---|---|
| **Budget:** another fee per client | Compare it with one wrong payment ($99,000 in the court case). The pilot caps the commitment |
| **AI:** "will it make up numbers?" | It cannot state a figure no tool returned; the answer is sent back. Every write waits for a person |
| **Competitor:** "QuickBooks, Xero, Ramp and BILL do this" | They match lines, alert on a changed account and guard their own payments. I found none that holds the invoices until a recorded callback to a number held before the change ([comparison](BRIEF_SOURCES.md)) |
| **Data:** clients' bank files going to a model | Which model answers, and what is redacted first, is their call before the pilot. Week one is `--check` on their files, which stores nothing |

## Assumptions and limits

- **No real data yet.** The data is invented but has the problems real files have: a bill with no number, one bill twice with its number written two ways, rows that are not bills, the email against the books on whom to call, the bank's capitals against the books' name. Code handles each and says why; what it cannot place goes to a person. The readers also ran on other people's public sample files.
- **Files, not live feeds.** The hold stops what the firm prepares, not a client who pays straight from BILL, QuickBooks Bill Pay or a bank portal.
- **The paid-to account is checked only where the bank prints it** (MT940, camt.053; many CSVs do not, and the tool counts those).
- **No bank has accepted the file** (SEPA `pain.001`; NACHA for US dollars, checked against the format's own arithmetic).
- **"A second person" is the signed-in person of the conversation**, not whoever clicks approve. The evidence page is not tamper-evident.
- **No model has run the agent's own choices**; the logic underneath is tested with no model. Built on my own runtime ([ORIGIN.md](ORIGIN.md)).
