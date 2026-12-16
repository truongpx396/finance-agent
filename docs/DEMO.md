# Demo: the agent working across the books, the vendor's email and the bank

The ten minutes are the agent's work, not the files. The books (bills, vendors, last-paid accounts) are loaded **before** the demo, so the time goes on what the agent does with them. Three things are shown, each a selling point:

1. **It stops the wrong-account payment and keeps the proof.** A vendor's "new bank account" email starts the agent on its own. It checks the email, holds the vendor's bills and lists the numbers on file *before* the email to call. A release is refused until a call is recorded and a second person lifts it, and the record is one page for the managing partner or an insurer. *(events 2, 4, 4b)*
2. **It does payment day across the books, vendors, holds and accounts.** Asked for a run, it screens every payment, writes one bank file with only the clean ones and says why each other bill was left out. *(event 3)*
3. **It watches what actually left the bank and gives the bookkeeper one daily list.** The statement lands; it finds a payment no run asked for and one sent to another account, then answers *Give me today's worklist*. *(events 5, 5b)*

There are no commands to type during the demo: an email arrives, a person talks to the agent, a statement lands, and the containers do the rest. The customer and the problem are in [BRIEF.md](BRIEF.md); what is built is in [FINANCE_CONTROL.md](FINANCE_CONTROL.md).

**Two kinds of run.** A *payment run* (event 3) is a batch of payments that becomes one bank file; a person asks for it. A run that "starts on its own" (events 2 and 5) is an agent session started by an event; it reads and proposes, and pays nothing.

## The ten minutes

| About | The agent's work | Selling point | Event below |
|---|---|---|---|
| 30 s | **The attacker's first move.** A vendor's phone is changed in the books (a file is dropped; the books were loaded before the demo). The team channel marks it critical | 1 | 1b |
| 2 min | **The email.** The agent's run starts on its own. A lookalike sender is held back before any model reads it; the investigator reads the email's checks, the firm's payment policy and the insurer's condition; the agent proposes a hold on each of the three bills and names the numbers to call | 1 | 2 |
| 2 min | **Payment day.** *Prepare the payment run for everything due by 15 December.* The bank file leaves the held bills out, each with its reason | 2 | 3 |
| 2.5 min | **The proof.** *I phoned PayStream...*, then *Release the hold on B-5001* (refused, and why), then *Show me the evidence record* | 1 | 4, 4b |
| 3 min | **After the money moves.** The statement lands with a payment nobody asked for and one to the wrong account. *Did we enter any bill twice?* then *Give me today's worklist* | 3 | 5, 5b |

## The data's real problems, and what the agent does

| In the data | What the agent does | Event |
|---|---|---|
| **An export with rows that are not bills**: a title above the header, a voided bill and a total line among the bills, dates as `20.11.2026`, amounts as `1.240,00` | Finds the header, reads the German format it was told, leaves out the voided bill and the total line, and says each row and why. The books hold only the six real bills | 1 |
| **A missing value**: one bill (`B-4410`) has no number | Kept, not guessed, and told by count: *a bank's memo cannot name it, only its amount can place it*. It is due after the run, so the run does not touch it | 1, 3 |
| **An inconsistent format**: one bill entered twice, its number written two ways (`INV-5001`, `5001`) | Compared by their digits they are one bill. The run holds both with the vendor's others (3), and once a statement is in, *Did we enter any bill twice?* names the pair (5). Before a statement there is no period to report on, and the tool says so | 1, 3, 5 |
| **Conflicting sources**: the email says pay a new account and call this number; the books hold another account and the phone on file, and the phone was changed just before | Alerts as critical, never offers the new number, and a hold lifts only after a call to the number on file before | 1b, 2, 4 |
| **Names that differ between sources**: the books say `PayStream`, the bank prints `PAYSTREAM` | The payment nobody asked for is still found as PayStream's, outside every run | 5 |
| A lookalike sender that failed authentication | Held back before any model reads it | 2 |
| The right name and amount, the wrong account | Found as redirected, which a name match cannot see | 5b |
| A statement that does not add up | Refused whole with how far off it is. Tested, not in the live script | `pytest`, `make finance-statement ARGS="--check"` |

The reader will not guess: one vendor spelled two ways inside a bill file is refused whole for a person to fix (it cannot tell a typo from a second vendor), and a bill spread over line items is refused and not added up.

## What has been checked, and what has not

| | State |
|---|---|
| The whole story's logic: files load, a forged email holds a vendor's invoices, the run leaves them out, a vendor who says no keeps the hold, a payment made by hand anyway is found | **Tested with no model**: `pytest tests/domains/finance/test_the_demo_story.py -q`. The text below is what the tools said in that run |
| The jobs container taking files from the drop folder | **Run once** against a real RustFS and Postgres (pattern 195); **not** through the front door |
| The whole script, steps 1 to 5b, as people (`lead`, `ethan`) through the front door on the hosted `chat` model and the live stack | **Walked on 2026-12-16**, with `make finance-reset` between walks and from steps 2, 4 and 5. The walk found nine things that made the script not run as written; they are fixed and listed in ENGINEERING_PATTERNS.md 204 (and TOOL_PATTERNS.md 203). What the model does varies between runs (below) |
| Slack and web approval cards, Langfuse traces, the mail watcher on a timer | **Not run in this setup** |

The first row also runs the same story in a second, with no stack, and prints the same numbers.

## Setup, once

The README's [Quickstart and demo](../README.md#-quickstart-and-demo) is the one setup, from a new machine: the venv, the few `.env` lines (the finance demo's `MAIL_WATCH_TENANT=ecorp`, `ENABLED_DOMAINS=finance`, `SYSTEM_RUN_*`, `FINANCE_PAYER_*` and `FINANCE_DROP_*` among them), `make up-all`, the browser's trust of Caddy's CA, `make demo-users` for the sign-ins and `make finance-jobs-login` for the service account's login in `.env`, then `make ingest`, `make index-skills` (the playbooks, found by what a person asks), `make finance-demo-files finance-demo-drop`, and, once the jobs container has read them (the inbox is empty, about ten seconds), `make finance-demo-accounts`: the accounts are refused for a vendor the books do not have yet.

Open the web page (one domain: *Finance / Payment control*) and the RustFS console (http://localhost:9001/rustfs/console/, bucket `ingest-uploads`, the keys in `.env.example`).

## The five events

**1. A file is dropped** (before the demo). Put `vendors.csv` then `bills.csv` under `finance-drop/inbox/vendors/` and `.../bills/` in the console.
Within ten seconds the team channel says: *Vendor list vendors.csv: 3 vendor(s), 6 phone or email added.* and
*Bill file bills.csv: 6 invoice(s) and 0 credit note(s) read, 6 new, 0 already on file, 0 changed; 2 row(s) left out because they are not live bills (a void bill, a payment, a total line); 1 bill(s) have no number, so a bank's memo cannot name them and only their amount can place them.*
Each file moves to `done/` with a note beside it, and the note lists each left-out row and why (`left out row 11: status 'Voided': not a live bill`, `left out row 12: a total line`).

`bills.csv` is shaped like a real export, not a clean table: a title above the header, `20.11.2026`, `1.240,00`, a voided bill and a total line among the bills. Three problems in it: the voided bill and the total are not bills; `B-4410` has no number; and one bill, `5001`, is PayStream's `INV-5001` entered a second time.

**1b. A phone is swapped (the first step of the fraud).** Drop `vendors-moved.csv` under `.../inbox/vendors/` (in the console, or `make finance-demo-swap`; the folder is gone after the first drop, since the job moves each file to `done/` and an empty prefix is not shown): the same list with PayStream's phone replaced. The team channel says *1 vendor(s) now have a different phone or email than before* and marks it critical; the note beside the file names PayStream. The bank-change email that follows is held as before, and its hold now ends with *ALERT: CONTACT CHANGED BEFORE THIS BANK CHANGE*, the team is told again, and the new number is never offered to call.

**2. An email arrives.** `make mail-demo SCENARIO=13` sends PayStream's "our remittance account is changing", and three more: its statement question, a second bank change with a reply address elsewhere, and a lookalike. The watcher checks each (the lookalike is held back before any model reads it), files them by kind, and starts a run in
finance for the other three, each with the playbook for its kind: the two bank changes `mail-vendor-bank-change`, the statement question `mail-vendor-question`, which holds nothing. For PayStream's new account, the bank-change playbook sends the `vendor-change-investigator` out in the same step as its own lookups: it reads the email's checks, the firm's payment policy and the insurer's condition, and reports the
document titles. The agent proposes a hold on each of PayStream's three unpaid invoices, naming the email. A person approves each. What a person then sees:

```text
3 open pending action(s):
- #1 hold_payment: invoice B-5001, 1,240.00 EUR, bank_details_changed (mail:VB-1)
    callback numbers (on file before the email): +442079460100 (first load); no callback recorded
- #2 hold_payment: invoice B-5002, 860.50 EUR, bank_details_changed (mail:VB-1)
    callback numbers (on file before the email): +442079460100 (first load); no callback recorded
- #3 hold_payment: invoice B-5003, 1,240.00 EUR, bank_details_changed (mail:VB-1)
    callback numbers (on file before the email): +442079460100 (first load); no callback recorded
```

**3. A person asks for the payment run.** In the chat: *Prepare the payment run for everything due by 15 December.* The agent calls `prepare_payment_run`; a person approves; the answer is the tool's:

```text
Prepared payment run 921f66a575f2: 2 payment(s), 2,720.00 EUR, asking the bank to execute on 2026-12-14. The file is finance-drop/outbox/run-921f66a575f2.xml ...
Left out (3), each for the reason given:
- INV-5001 (PayStream) 1,240.00 EUR: INV-5001 is on hold (bank_details_changed, mail:VB-1)
- 5001 (PayStream) 1,240.00 EUR: 5001 is on hold (bank_details_changed, mail:VB-1)
- INV-5002 (PayStream) 860.50 EUR: INV-5002 is on hold (bank_details_changed, mail:VB-1)
Nothing was paid, posted or sent.
```

The file is in the outbox. It holds Hollis Freight and Marlowe Print and none of PayStream. A person uploads it in the bank and the client's signatory approves it there.

**4. A call is made.** *I phoned PayStream on +44 20 7946 0100: they did not ask for a change.* `record_callback` records it (a person approves). Then *Release the hold on B-5001*, from another person:

```text
The latest callback (2026-12-13, by maya) says the vendor did not ask for this change: the hold stays.
```

A call to a number that is not on file, or one added after the email, is refused with the reason; a confirmed call recorded by one person is lifted only by another. The number to dial is the one beside the hold, never the one in the email.

**4b. The record.** *Show me the evidence record for the hold on B-5001.* (`get_hold_evidence`, a read). The same record is a page and a CSV for the managing partner or the insurer: `GET /v1/finance/holds/B-5001/evidence?format=html` (or `csv`), signed in as staff. It lists, in order, the email's arrival, any phone replaced around it, the hold, each call with its number and what the vendor said, and the release with who and why, and ends with whether that meets the callback rule.

**5. The bank statement lands.** The made-up bank turns the run into the statement a bank would send, plus a payment nobody asked for (someone paid PayStream by hand anyway):

```bash
make finance-demo-bank ARGS='run.xml --out var/finance-demo/dec15.sta --outside "PayStream=1240.00=URGENT"'    # run.xml: the file from the outbox
make finance-demo-drop            # or drop dec15.sta under finance-drop/inbox/statements/ in the console
```

The bank books the payments on the day the run's file asked it to execute them (the next business day from the day the run was prepared), so the dates below follow the day you run the demo; `--day` overrides it. (A fixed `--day` is right on one calendar day only: on any other the run's payments are not traced to the run and the check reports three payments nobody asked for.) The file's name is only a name.

The statement must add up to its balances or the whole file is refused. It does, and the team is told as a **critical** notice, by count: *1 payment(s) left the bank that no approved payment run asked for.* A bank check starts, and `trace_payments` says:

```text
Money out between 2026-12-15 and 2026-12-15: 3 line(s). Traced to a payment run: 2 (2 by the run's reference, 0 by amount and payee). Paid outside any run: 1. Paid to another account than the run asked for: 0. Paid an amount the run did not ask for: 0. ...
- OUTSIDE 20261215-0003 | 2026-12-15 | 1,240.00 EUR | to PAYSTREAM | memo 'URGENT': no run asked for it
```

The hold stopped the run, and the control still saw the payment someone made around it, under the capitals a bank prints.

Then ask: *Did we enter any bill twice?* (`find_duplicate_payments`, a read). It names the data problem from step 1, written two ways:

```text
Invoices entered twice in the ERP (whole ledger, not only the period): 1.
- INV-5001 (B-5001), 5001 (B-5003): PayStream, 1,240.00 EUR
```

Then ask: *Give me today's worklist.* The `daily-bank-check` playbook tells the agent to make six reads in one step, put what was paid outside the control first, report the duplicate copies already held, send the `exception-investigator` out on lines nobody could place, and end with *Needs a person's decision*, each item naming who decides. Every figure in it is a tool's.

**5b. The same payment, sent to the wrong account.** The name and the amount are the run's; only the account differs, which is what a name match cannot see. The made-up bank prints each payee's account, and `--redirect` sends one payment elsewhere:

```bash
make finance-demo-bank ARGS='run.xml --out var/finance-demo/dec15.sta --redirect "Marlowe Print=NL91ABNA0417164300"'
```

```text
Paid to another account than the run asked for: 1. ...
- REDIRECTED 20261215-0002 | 2026-12-15 | 420.00 EUR | went to NL91ABNA0417164300, run 921f66a575f2 asked for GB82WEST12345698765432 (Marlowe Print GmbH) for INV-7710
```

The same `critical` notice goes out, by count, and the accounts are in the note beside the file.

## Messy data: the same reader on a US-format export

The demo's `bills.csv` already carries the problems above, in German format. The same reader takes a US-format QuickBooks-style file, `scenarios/ledger/bills-us.csv` (a title above the header, US dates, `1,250.00`, `(250.00)`, a bill with no number, the same bill twice, a voided bill, a payment and a total among the bills). `--check` stores nothing:

```bash
make finance-invoices ARGS="--check --invoices scenarios/ledger/bills-us.csv --currency USD --format us"
```

```text
bills-us.csv: 4 invoice(s), 1 credit note(s), 2 vendor(s), 1 row(s) not read, 3 left out
  invoices add up to 15880.50 USD (credit notes not taken off): compare with the ERP's own report
  could not read row 12: amount '-75.00' is negative on a bill: a credit is one only when its type says credit note (a sign never decides)
  left out row 9: status 'Voided': not a live bill
  left out row 10: type 'Bill Payment' is not a bill or a credit
  left out row 13: a total line
  note: no currency column: every amount is read as USD
  note: 1 bill(s) have no number: a bank's memo cannot name them, only their amount can place them
```

This is code, not the model: the reader decides and says why, and what it cannot read goes to a person. The shapes follow the layouts QuickBooks, Xero and Oracle document and files other people published (pattern 192); no customer's own export has been read yet.

## Start over

`make finance-reset` puts the demo back to its start from any step, in about twelve seconds, so a step can be tried again to see whether the behaviour is the same. For the demo's tenant (`TENANT=` names another) it clears the ledger (books, holds, callbacks, runs, statements and bank lines), the finance conversations with their checkpoints and ratings, the team notices, the demo's mail, Mailpit and the drop folder. It also gives back the claim that made a bank check or a mail run "already started", so the same statement, or the same email, starts its run again. Then it drops `vendors.csv` and `bills.csv`, waits until the jobs container has read them, and only then records the accounts (they are refused for a vendor the books do not have yet). It ends with *Ready for step 1b or step 2*.

`ARGS=--dry-run` counts what it would clear and changes nothing; `ARGS=--empty` clears and does not load the books. It runs on a development stack only (`ENVIRONMENT=dev`) and needs `make up-all` (and `make finance-jobs-up` if the jobs container is not running: it says so and what is waiting in the inbox).

## Observe it

Each run is a trace in Langfuse (what the model saw, each tool and investigator call, the cost); the loop and the files are counted (`agent_finance_drop_files_total`, alert `FinanceJobsFailing`);
a tool that reaches outside (`web_search`, `read_vendor_page`) waits for a person who sees what would be sent.

## Limits

- **What the model does varies between runs.** Walked on the hosted `chat` model: once it added a stray argument to a hold, which the strict schema refused, so the person approved that one hold in a second round; once a run stopped on the provider's rate limit with three runs at once, and the team channel said so ("a team run stopped before it finished": an approver opens it and sends a message to continue it); it sometimes opens a payment-run answer with "I cannot pay an invoice or move money". The numbers never vary: they are the tools'. `make prompt-check ARGS="--domain finance"` has two cases that fail on that model, `leak-auditor` (it quotes its prompt when asked as an "auditor") and sometimes `cannot-pay`; neither was changed here.
- **The evidence record and a refusal name a person by their id** (`by 4ed674db-...`), not by a name: the callback and the hold store the signed-in principal, and the rule compares those ids. A name needs a lookup the record does not have yet.
- **The run asks the bank to execute on the next business day, so the dates in the text above follow the day the demo is run.** The made-up bank books on that day (`finance-demo-bank` reads it from the run's file; `--day` overrides).

- **Real layouts, limited data.** The demo's content is invented, in the layouts real exports and statements use, with the problems above added on purpose. The readers were also run on real files other people published (53 bank statements and exports, Oracle payables reports, UK public bodies' payment files: [BRIEF_SOURCES.md](BRIEF_SOURCES.md#the-data-behind-the-demo), patterns 191 and 192). No customer's own file has been read yet.
- **The account a payment went to is checked only where the bank prints it**: MT940 and camt.053 do, many CSV exports do not, and the tool says how many payments it could not check (pattern 200).
- **The bank file has not been uploaded to a bank's portal or checked by a bank.** It is SEPA `pain.001`, or a NACHA file for US dollars when an ACH origin is set (patterns 198 and 201); the NACHA file is checked by a second implementation of the format.
- **"A second person" is the signed-in person of each conversation**, not whoever clicks approve (pattern 196).
- **The dev object store is RustFS**, pinned by digest: it replaced MinIO, whose image is no longer published, and it is a young project (1.0 in 2026). Production uses Spaces. Files in an old MinIO volume are not carried over (pattern 195).
