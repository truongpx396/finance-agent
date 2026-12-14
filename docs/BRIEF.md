# Brief: a payment-control agent for a bookkeeping firm

Repo: https://github.com/truongpx396/finance-agent · what runs, in what order: [DEMO.md](DEMO.md).

## What it is for

**One job: before a client's money leaves, make sure it goes to the right account, once, and keep the proof the firm checked.** It is a control in front of whatever pays, for the payments a bookkeeping firm prepares. It is not a bookkeeping tool.

**For**
- A firm that prepares or approves vendor payments for clients and answers for them (payment prep, AP as a service).
- Holding a vendor's invoices when its bank details change, until a person has phoned a number the firm already had and the call is recorded.
- Screening a payment batch before it goes to the bank, then tracing what left the bank to an approved run and the account it asked for.

**Not for**
- Bookkeeping, matching or closing the month: QuickBooks, Xero and Ramp do that.
- Paying: nothing here pays, posts to the ERP or contacts a vendor.
- A client who pays straight from BILL, QuickBooks Bill Pay or a bank portal: a change made there is not seen yet (see the limits).
- Replacing a person: it holds and records; a person phones and a person releases.

## The problem, and the evidence

**Northbridge Bookkeeping** (fictional): 15 people, about 120 small-business clients on QuickBooks Online or Xero. It prepares vendor payments for about 40 of them.

| Pain | What happens | Evidence |
|---|---|---|
| **Wrong account** | A client nearly paid a "vendor's new bank account" email from a hijacked mailbox. The usual attack first changes the vendor's phone, so the callback reaches the attacker | Business email fraud is the second-largest reported cybercrime loss in the US: about $3.05B in 2025 across roughly 25,000 complaints ([FBI IC3, as reported](https://securityweek.com/fbi-cybercrime-losses-neared-21-billion-in-2025)); 74% of organisations reported it ([AFP 2026](https://www.financialprofessionals.org/publications-data-tools/reports/survey-research-economic-data/Details/payments-fraud)). U.S. Bank says the failures behind these losses are almost always procedural, and names a missing out-of-band check of a vendor's bank change as a root cause ([U.S. Bank](https://www.usbank.com/corporate-and-commercial-banking/insights/risk/mitigation/BEC-recognize-a-scam.html)) |
| **Paid twice** | A duplicate payment found at year end: the same bill entered twice, its number written two ways (`INV-5001`, `5001`) | Northbridge's own finding (invented for this exercise); no outside figure is claimed |
| **No proof** | When money is lost the firm is asked what it did. Many policies pay only if the firm phoned a number it already had and kept a record (broker guidance: check the wording). Today nobody could show it | An appeals court refused an accounting firm's claim for $99,000 of client money wired on fake emails ([Business Insurance](https://www.businessinsurance.com/Chubb-not-liable-for-accounting-firm-fake-email-loss/)); courts have split on similar losses, so cover turns on the wording, and practitioner commentary says the firm's own written controls are what is examined ([commentary](https://www.myinsurect.com/post/ai-fraud-and-professional-liability-why-service-firms-that-handle-client-money-face-unique-exposure)) |

## Where it fits, and where it does not

| | What they do | The gap |
|---|---|---|
| **QuickBooks, Xero** (and their AI) | Match the easy bank lines; Xero's AI does it in beta ([reported](https://gravity.fast/blog/xero-ai-agent/)). They close the month | Each sees one company's books. Neither checks a payment before money leaves or traces it afterwards |
| **QuickBooks approvals** | Bill approval and payment-release workflows, and roles, only on QuickBooks Online Advanced or Bill Pay Elite; on a downgrade "bills that need to be approved can be paid without approval" ([Intuit](https://quickbooks.intuit.com/learn-support/en-us/help-article/manage-workflows/set-use-bill-approval-payment-release-workflows/L1IOLL9hv_US_en_US)) | A client on a lower plan has no approval step to hang a callback on, and the approval is not a call to a number held before the change |
| **Ramp, BILL** | Ramp flags changed bank details in payments made *through it* ([Ramp](https://support.ramp.com/bill-pay-fraud)). BILL emails the vendor to confirm a manual bank change and makes a one-cent test deposit; its help page says payments can be scheduled before the vendor confirms ([BILL](https://help.bill.com/direct/s/article/360040327752)) | A flag, a vendor email or a test deposit is not a recorded callback to a number the firm already had. A firm that pays from a bank portal has none of it |
| **VendorAlert, Xero's Assurance dashboard** | Tell someone a supplier's bank account was edited: VendorAlert is a read-only Xero app that alerts the people you choose ([listing](https://apps.xero.com/sg/function/payments/app/vendoralert)); Xero says advisors see contacts whose bank details were edited in Assurance or the History and Notes report ([Xero ideas](https://productideas.xero.com/forums/939198-for-small-businesses/suggestions/45196966-bank-account-changes-report-showing-contact-s-name)). Xero's own change alert goes only to the person who made the edit ([Xero ideas](https://productideas.xero.com/forums/939198-for-small-businesses/suggestions/44961181-contact-email-notification-notify-all-users-or)) | Detection only: no hold on the vendor's invoices, no approval step, no record of who phoned which number or who lifted it |
| **Trustpair, Eftsure** | Verify payee accounts; quote-only pricing ([Eftsure](https://eftsure.com/pricing)), Trustpair's own page says tailored to each enterprise ([Capterra](https://www.capterra.com/p/187396/Trustpair/)) | Priced and set up per company, not something a 15-person firm can price for forty clients |

In three moments, for the payments a firm prepares: **before** (a bank-change email holds that vendor's invoices; releasing needs a recorded callback to a number the firm already had, and a release by someone other than the person who recorded it; a phone changed just before the email is a critical alert, and that new number is never the one called), **at the run** (a bank file with only the payments that passed the screen), **after** (every payment out traced to an approved run and the account it asked for, so one made around it, or sent elsewhere under the right name, is found). What a firm buys is the record: one printable page (or CSV) per hold with the email and when it arrived, who phoned which number, what the vendor said, and who lifted the hold and why.

## The rule, and what the model does

**The model never produces or changes a number. Plain code does, and anything the code cannot place goes to a person.** The model reads the email, sends two investigators out in parallel, searches the firm's own documents, explains and proposes. Every write waits for an approver; nothing pays, posts or contacts a vendor. A figure in an answer must be one a tool returned, and that holds for the investigators too.

## The two people in the room

| | Cares about | What I'll show |
|---|---|---|
| **Managing partner** (owns the budget) | Cost per client, time to roll out, liability if it misses a fraud, what clients will think | A 4-week pilot on 3 clients, a fee of [[PRICE]], and a one-page record per hold for the insurer: who phoned which number, when, and who lifted the hold |
| **Systems lead** (technical expert) | Where numbers come from, how answers are checked, client data, whether it works | The rules in plain code, a statement that must foot, approvals and exactly-once writes, tests, and the limits below |

## Objections

- **"Will it make up numbers?"** It cannot state a figure no tool returned; the answer is sent back.
- **"QuickBooks / Xero / Ramp / BILL already do this."** They match lines, alert on a changed account and guard their own payments. I found none that holds the vendor's invoices until a callback to a number held before the change is recorded; this does, and keeps the record.
- **"Our clients' data."** Which model answers, and what is redacted first, is the firm's decision before the pilot. A search or a page address leaves only after a person approves it.

## Assumptions and limits

- **No real data yet.** The data is invented; no customer's file has been read. The readers ran on other people's public sample files. The pilot's first week is `--check` on a client's own files.
- **Files, not live feeds.** A person exports the statement and the ERP's bills (or drops them in a folder). No bank API, no QuickBooks connection.
- **The hold stops what the firm prepares.** A client who pays straight from BILL, QuickBooks Bill Pay or a bank portal is not stopped: a bank change made in those tools is not seen yet. The next step is reading vendor changes from QuickBooks (read-only, by its change feed), so a change made there starts the same hold.
- **The account a payment went to is checked only where the bank prints it.** MT940 and camt.053 do; many CSV exports do not, and the tool says how many payments it could not check.
- **No bank has accepted the file yet.** It is SEPA `pain.001`, or NACHA (credits to checking, no balancing debit) for US dollars; the NACHA one is checked against the format's own arithmetic, not a bank's portal.
- **"A second person" is the signed-in person of each conversation**, not whoever clicks approve.
- **The evidence page is assembled from the records, not signed.** It shows what was recorded; it is not tamper-evident.
- **No model has run the agent's choices** (investigators, holds, explanations); only first decisions on a small local model were tested earlier. The logic underneath is tested with no model.
- **Built on my own runtime** (approvals, exactly-once writes, tracing). The finance domain is new for this exercise ([ORIGIN.md](ORIGIN.md)).

[[YOUR REASON: your own connection to finance or bookkeeping work, in one or two sentences.]]
