# The data: where it comes from, what is done to it, where it goes

What data the payment-control assistant works on, where each kind comes from, what is wrong with it in practice, what the system does about that, how often it arrives, who owns it once it is in, and what leaves. [FINANCE_CLOSE.md](FINANCE_CLOSE.md) says what is built, piece by piece; this page says it by kind of data. Where a thing is not built, it says so (the last section lists them).

State of the code on 2026-12-13, with the statement-file readers of pattern 191 and the invoice loader of pattern 192.

## The short version

- **Everything comes in as a file a person hands over.** There is no live connection to a bank or an ERP. A person downloads or exports, then runs one command.
- **The books are not the agent's.** The agent reads the ledger and can write exactly two things: a hold on an invoice's payment, and the lifting of one. Both wait for a person's approval. It cannot pay, post to the ERP, change where a vendor is paid, or contact anyone.
- **A bank file goes in only if it adds up.** Opening balance plus the lines must equal the closing balance to the cent, or the whole file is refused and nothing is stored.
- **Every figure is computed by code, on demand, and never stored.** Matches, totals and verdicts are recomputed from the ledger each time they are asked for, so none can go stale or disagree with the rows.
- **What leaves:** the text the model needs to answer (to the model provider), traces of that, short notices (counts, line numbers, codes), and one CSV a person pulls (the holds). A search query or a page address goes out only after a person approved it. Nothing goes to a bank, an ERP or a vendor.

## The map

```mermaid
flowchart LR
  subgraph SRC["Comes in (a person hands over a file, or the watcher reads a mailbox)"]
    BS["Bank statements<br/>MT940, camt.053, CSV"]
    INV["Invoices, credit notes<br/>from the ERP"]
    VEN["Vendor names"]
    ACC["Vendor bank accounts<br/>and payment history"]
    PB["Payment batch<br/>CSV or pain.001"]
    ML["Vendor emails<br/>shared Gmail, read-only"]
  end

  subgraph DOOR["Checked at the door"]
    FOOT["Statement must foot;<br/>unreadable rows reported"]
    SCR["Batch screened,<br/>writes nothing"]
    MCH["Mail checks run<br/>before any model"]
  end

  subgraph DB["Ledger in Postgres, one tenant per row"]
    LED["bank lines, statements,<br/>invoices, vendor names, rejected rows"]
    VA["vendor accounts, batches"]
    MI["mail items, 30 days"]
    HOLD["holds and releases"]
  end

  AG["Agent: read-only tools<br/>+ hold and release after approval"]

  subgraph SENT["Goes out"]
    P["The person: answer, worklist"]
    CSV["Holds CSV<br/>a person pulls it"]
    NOT["Notices: counts, line numbers, codes"]
    LLM["Model provider:<br/>the tool results it needs"]
    TR["Traces, usage records"]
  end

  BS --> FOOT --> LED
  INV --> LED
  VEN --> LED
  ACC --> VA
  PB --> SCR --> VA
  ML --> MCH --> MI
  LED --> AG
  VA --> AG
  MI --> AG
  AG --> HOLD
  AG --> P
  AG --> LLM
  AG --> TR
  HOLD --> CSV
  SCR --> NOT
  MCH --> NOT
```

## At a glance

| Data | Source of truth | How it gets in today | How often it is likely to arrive | Who owns it once it is in | Table |
|---|---|---|---|---|---|
| Vendor phones and emails | The ERP's vendor list (its phone and email columns) | The same file as the vendor names | When the list is loaded | A person: the agent cannot write it | `fin_vendor_contacts` |
| Bank statements | The bank | A file a person downloads, then `make finance-statement` | Daily to monthly, as often as someone exports; at least before each payment run | The bank: a stored line is never overwritten | `fin_bank_lines`, `fin_statements` |
| Invoices and credit notes | The ERP (a QuickBooks Online Bill is an invoice, a VendorCredit a credit note) | A file a person exports from the ERP, one row per bill, then `make finance-invoices` (`make finance-load` is the seeded demo month) | Before each close at the least; daily only if someone exports that often | The ERP: one that arrives again changed is updated | `fin_invoices` |
| Vendor names | The ERP's vendor list, and a person's corrections | A vendor list a person exports (`--vendors`), plus the names printed on the bills | When a vendor is added or a bank spells a name a new way | A person | `fin_vendor_names` |
| Vendor payment accounts | Payment history, and a person's phone call to the vendor | `make finance-screen ARGS="accounts import / verify / paid"` | After each safe batch; whenever a vendor confirms a change | A person only. No agent tool writes it | `fin_vendor_accounts` |
| Payment batches | The payables system, before it goes to the bank | `make finance-screen` (checks, writes nothing) or `make finance-batch` (keeps and tells the team) | Each payment run, weekly for many teams | Whoever submitted it; kept under a digest of its lines | `fin_payment_batches` |
| Vendor emails | A shared Gmail mailbox | `make mail-watch`, read-only (`gmail.readonly`) | A cron job; the example in the job is every 15 minutes | The mail provider. The copy here is deleted after 30 days | `mail_items` |
| Holds | Proposed by the agent, approved by a person | The `hold_payment` and `release_hold` tools, after approval | As they happen; at most 25 proposed per person per 24 hours | The assistant records, a person releases | `fin_pending_actions` |

## Each kind of data

### Bank statements

**Source.** The bank's own export: MT940 or camt.053 (what most European banks send) or a CSV (what most US banks and neobanks send). One file can hold several statements and several accounts.

**What is wrong with it in practice.** Every bank writes the same format a little differently, and a CSV is not a format at all:
- MT940 differs by bank: a German `?NN` subfield layout, a Dutch `/NAME/ /REMI/` tag layout, an invoice number cut across two 65-character lines, a blank where the entry date goes, a bank's own tag, several `:86:` lines for one entry.
- A CSV can open with a summary block above its header, list the newest line first, write two-digit years (`08/15/22`, `15.04.26`), add a time of day to the date, use a comma or a dot for decimals, come in Windows-1252 with umlauts in its headers, carry pending or reverted rows with no booking date, or have no balance column at all.
- The sign means opposite things on different banks (debit negative on one, credit negative on another). Guessing it turns a refund into a payment.
- A line can be missing, doubled or out of order. A file can be a filtered export. A free-text field names no counterparty.

**What the system does.**
- The format is found from the content, not the file name (`app/domains/finance/rules/statement_files.py`).
- **Footing is the proof the reading is right**: opening plus the lines' movement must equal the closing balance exactly, every line must be on the statement's account, currency and days, and no row may have been unreadable. If not, the whole file is refused with how far off it is and which way, and nothing is stored. A CSV with a running balance is also checked line by line, and a break names the row.
- The direction is never guessed from a sign. A CSV with one signed amount column needs a person to say `--negative out` or `in`.
- A row it cannot read is excluded and reported with its reason, never repaired. A row with no booking date, or a state of pending or reverted, is left out and said.
- A currency it does not know (146 ISO currencies are known) is excluded and reported. Amounts in two currencies are never added or converted.
- A statement that does not join the one before (a month missing) is reported, not refused.
- Importing again is harmless: a line is keyed by the bank's own id and kept as it is. One that arrives again with different content is reported and left alone.
- **Kept:** the lines and the statement's balances (the proof it was checked). **Not kept:** the raw file.

**Evidence.** The readers were built on invented files, then run on 22 MT940 and camt.053 files and 31 bank CSV exports other people published (pattern 191). No customer's file has been read.

### Invoices, credit notes and vendor names

**Source.** The ERP. The one named as the target is QuickBooks Online: a Bill is an invoice here, a VendorCredit is a credit note (`kind = credit_note`), an Account is a bank account label. That mapping is a plan, not code: the loader reads a CSV a person exports, and no ERP's own export has been read (below).

**What is wrong with it in practice.**
- One invoice is written many ways (`INV-0042`, `0042`, `42`, `PMT ACME INV 42`), and a year inside the number (`INV-2026-0114`) is not the number.
- The same bill is entered twice. A vendor's credit note is not a payment and is not owed. An invoice changes after it was paid or held against.
- A bank's payer name is not the vendor's name (`ACME GMBH`, `ACME`, a typo).
- An export is not tidy. QuickBooks's own import layout is one row per line item, so a bill number repeats with different amounts; Oracle's payables report has no id and repeats the bill's amount on every line; void bills, payments and total lines sit among the bills; a credit is a negative number or a type word, depending on the system; `03/04/2026` is two days.

**What the system does.**
- The matching rules are code (`app/domains/finance/rules/reconciliation.py`): four outcomes, each with the sentence that justifies it. What no rule can settle is left for a person and says why.
- Invoice numbers are compared by all their digit runs, so a memo may drop leading parts but never add one; a memo that fits two invoices is left for a person.
- Vendor names are a table a person can read and correct. A name outside it counts only when it is close to exactly one vendor, and then the line is flagged for review. An alias never moves from one vendor to another.
- Same vendor, number, currency and amount twice is reported as a duplicate bill.
- **The file is read only where nothing has to be guessed** (`make finance-invoices`, pattern 192). Columns are found by name. A row it cannot read is reported with its row number and reason and stored as excluded, so a later reconciliation can say a bill is missing from the books. A void bill, a payment or a total line is left out and said. A sign never makes a credit note (its type must say so), a bill spread over line items is refused and not added up, and an amount in the wrong date or number format is refused with its row. `--check` reads and describes, with no database.
- It adds and updates, and never deletes: a second export that overlaps the first adds nothing twice.
- An invoice that arrives again changed is updated (the ERP owns it), and the open actions on it are listed to be rechecked, because what they recorded may no longer be true.

**Evidence.** Run on other people's files (2026-12-13): five Oracle payables reports from a library-system plugin for a London borough (each read as one bill, the repeated line amounts said once), a QuickBooks-style bills file of 208 bills (a benchmark's data, not an export), 40 purchase bills with lakh digit grouping, and 4,719 payment lines from five UK councils' and departments' "spend over £500" files, which are payments with a transaction number and no invoice number: where that number repeated across different amounts the file was refused, correctly, because it is not an id. They are not a customer's books.

**Gap, the largest one.** **No ERP's own export has been read.** The column names are the ones QuickBooks's bill import, Xero's bill template, Oracle's payables report and the year test use; QuickBooks's reports are customised per company and Xero's template is downloaded from inside Xero, so neither was checked against a real file, and a localised ERP's headings (German, French, Spanish) are not known. A bill with no number can be placed only by its amount (said in a note). An open balance, payment status and tax are not kept: the ledger holds what was billed. A corrected file's old exclusions stay listed until the ledger is rebuilt.

### Vendor bank accounts and payment history

**Why it matters.** A vendor's bank account being quietly changed is how a payment is stolen. The screen compares each payment in a batch with the account that vendor was last paid on.

**What the system does.**
- Accounts are stored normalised (no spaces or hyphens, capitals). `last_paid` moves forward only, and only for a batch that was safe at that moment, so an account an attacker slipped into one flagged batch never becomes "the one we always use".
- A person confirms an account with the vendor by phone, on a number the books already held (`accounts verify`).
- **The agent has no tool that writes this table.** An email, a chat message or a model never changes where a vendor is paid.

### Payment batches

**Source.** A CSV or a pain.001 file from the payables system, before it goes to the bank.

**What the system does.** Each payment is checked against the books: a held invoice (with the email behind it), an invoice already paid, more than is owed, a payee that is not a vendor, an invoice that is another vendor's, a mistyped IBAN (mod 97), the same payment twice, and an account that is not the one last paid. The batch is safe only when every line is clean and nothing was left unread. `make finance-screen` writes nothing and exits 1 when not safe, so it can gate a payment run. `make finance-batch` also keeps the batch under a digest of its lines (the same file again is the same row), tells the team, and starts a finance run when it is not safe. **The agent never receives the file or a path; it is given the batch's id.**

### Vendor emails

**Source.** A shared mailbox, read through Gmail's read-only scope. Only a message that looks like vendor billing (a change of bank details, for example) is routed to finance.

**What the system does.**
- The watcher stores the message's plain text (cut at 20,000 characters; attachments are only named) and deletes it with its row 30 days after it was received. No worker holds a mailbox credential: the agent reads the stored copy.
- Checks run before any model reads it. A lookalike sender domain with failed authentication is held back.
- The agent reads mail only through read-only tools and treats it as untrusted data, never as an instruction. A hold for changed bank details must cite the email (`mail:<id>`), checked to exist and to be filed as vendor billing.
- A rerun stores nothing twice (a message is keyed by its id).

### Holds

A month is not signed off here: closing a month is the ERP's own closing date (pattern 193). A hold is a row saying an invoice must not be paid yet: it records who proposed it, why, the evidence, and later who released it and why. A hold only blocks; nothing here moves money. The same decision cannot be recorded twice (a key built by code from the kind and the invoice), and a replayed turn records nothing new.

## What the agent owns, and what it gets

| | What |
|---|---|
| **Gets from others, reads only** | Bank lines and balances, invoices, vendor names, vendor accounts, payment batches, emails |
| **A person owns, the agent cannot write** | The ledger loads, vendor accounts, the answers a team scores a year against |
| **The agent writes, after a person approves** | A hold, and the lifting of a hold. Nothing else |
| **Computed on demand, never stored** | Match outcomes, totals per currency, invoice balances, duplicate findings, batch verdicts, the period an answer is about |
| **The runtime's own records** | The conversation and its steps (so a turn can be resumed), which steps a turn ran, a record that a tool call already ran (so a replay writes nothing twice), the cost of each model call, traces of what the model saw |

Every table carries `tenant`, and every statement names it. The tenant comes from the signed-in identity, never from an argument the model can set.

## What goes out, and to whom

| To | What | Notes |
|---|---|---|
| **The model provider** | The person's message, the system prompt and each tool's result: period figures per currency, up to 25 listed lines with their memo and counterparty, vendor positions, up to 60 payments of a screened batch (payee, reference, account), an email's stored text, the vendor's phone numbers beside a bank-details hold, passages of the firm's own documents, and what an investigator reported | In the dev stack the `chat` alias is a hosted model reached through the LiteLLM proxy; a local model is opt-in. **Raw statement and batch files never go to the model.** Text from a bank, a file or an email is wrapped as untrusted data. Which provider, under what terms, or a local model, is a decision for a customer with real data, and the repository does not make it |
| **Traces** | What the model saw and answered (Langfuse, in the stack), and a usage record per model call (cost) | Tool results are scrubbed of credential shapes only, not of names, amounts or account numbers (pattern 32). Deleting a conversation does not delete its trace |
| **The team's channel** | Slack (through the tenant's connectors) and a notice in the web client | A screened batch names line numbers and finding codes, never a payee or an account. A mail digest carries counts, flags, a reference and a cleaned sender domain, never a subject or body |
| **The payment run** | `make finance-export ARGS="holds --tenant T"`: invoice id and number, vendor, amount, currency, reason, evidence, who proposed it, when | A person runs it. Text cells are written so a spreadsheet cannot run them as formulas. **Nothing reads this file automatically yet** |
| **The approver** | A card saying in words what a hold or a release would do | On the web, Telegram or Slack |
| **The object store's outbox** | The bank file of a payment run: each payee's name and account, the amount and the invoice number | A person downloads it (the RustFS console) and uploads it in the bank's portal. Nothing sends it |
| **A search service and a vendor's own website** | A search query, or the address of a page, after a person approved it | `web_search` and `read_vendor_page`: the person sees what is sent. The site sees the request. Nothing from the ledger is in either |
| **A bank, the ERP, a vendor** | Nothing | No tool pays, posts or sends |

## When, and how often

| What | Trigger | Likely cadence | Where it is set |
|---|---|---|---|
| A bank statement | A person has an export | Daily to monthly | `make finance-statement` |
| The mailbox | Cron | Every 15 minutes in the job's own example. A pass handles at most 50 messages and the first one looks back 24 hours | `scripts/jobs/mail_watch.py` |
| The daily bank check | Cron, after the statement is loaded | Once a night (the example is 01:30), for yesterday; a person can ask for the same worklist any time in the chat. The same day twice finds the run it already started | `scripts/jobs/finance_nightly_close.py` |
| A payment batch | A person submits it | Each payment run | `make finance-screen`, `make finance-batch` |
| A question | A person | Any time | The chat |
| An invoice or vendor load | A person exports from the ERP | Before each payment run | `make finance-invoices` |

Nothing here is real-time. The books are as fresh as the last file someone loaded. Every trigger above is still a command a person or cron runs on the host; the next step is a container that starts them from events (a file dropped in a folder, an email, a schedule).

## How long it is kept

| Data | Kept |
|---|---|
| Bank lines, statements, invoices, vendor names, vendor accounts, rejected rows | Until an operator removes them. There is no automatic deletion, and the only replacement is a development tool |
| The raw statement or batch file | Not kept (the statement's balances and the batch's lines are) |
| A stored email, body included | 30 days (`MAIL_RETENTION_DAYS`) |
| A conversation and its steps | Until an operator sets `CHECKPOINT_RETENTION_DAYS`; it is off by default |
| Usage records | 400 days by default |
| A released hold | Kept, with who released it and why: the audit trail |

## What a pilot needs from a customer

1. A year of bank statements per account, in the bank's own export (MT940, camt.053 or CSV), so the readers can be run on a real file first with `make finance-statement ARGS="--check file"`, which prints only counts, dates and balances and stores nothing.
2. The ERP's bill list for the same time, **one row per bill, not per line item**: the ERP's own id, vendor, number, amount, currency, issued, due, and the credit notes with a type that says so. Run `make finance-invoices ARGS="--check --invoices file.csv"` first: it prints counts, row numbers, reasons and the total per currency to compare with the ERP's own report, and stores nothing.
3. The vendor list, with every name a bank might print (`--vendors`).
4. The team's own answers for a closed month (which payment settled which invoice), to score with `make finance-year`. This is the only number that settles accuracy.
5. A recent payment batch and the vendors' bank accounts as last paid, if the batch screen is wanted.
6. A decision on where the model runs, before any real figure is sent to one.

## What is not built

1. **No ERP integration, and no ERP's own export has been read.** The loader takes a CSV a person exports (pattern 192); it is not a QuickBooks or Xero connection, and its column names are those of the documented layouts, not of a real file from either.
2. **No live feeds.** No bank API, Plaid, BAI2 or QuickBooks Online connection. A person hands over each file.
3. **Nothing consumes the holds file.** A payment run that does not read it still pays a held invoice.
4. **Real data and the model provider.** Nothing in the repository decides where a customer's figures may be sent, and the traces keep names and amounts.
5. **No customer's file has been read**, and formats beyond the ones tried may differ. Footing refuses a misread file; it does not tell how often a real export would be refused.
6. **No retention for the ledger or for traces,** and no export of everything held about one vendor.
7. **A statement's opening is compared with the previous closing and a break is reported, never refused,** and invoices are not tied to a month.
