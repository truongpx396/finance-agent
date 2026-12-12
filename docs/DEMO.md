# Demo walkthrough

This page says what the demo shows and how to run each part yourself. The customer and the problem are in [BRIEF.md](BRIEF.md).

| Part | Needs | State |
|---|---|---|
| 1. The data and its problems | Python 3.13, nothing running | Run on 2026-12-12; the output below is copied from it |
| 2. Questions to the agent | `make up` and a model | The first decision of each question is checked by `make prompt-check` (11 of 13 cases pass on a local 7B model). Not yet run end to end on the hosted model. |
| 3. A vendor's bank-change email | `make up`, Mailpit and a model | The replay of the email scenarios passes in CI. Not yet run live. |
| 4. A payment file before it goes to the bank | `make up` for the commands; the output below needs nothing | The output below is the same code run in memory over the test fakes (2026-12-12). Not yet run by hand on a live stack, and no model has been run on its tool. |
| 5. Statement files and the one-year test | Python 3.13, nothing running | Run on 2026-12-12; the output below is copied from it |

## 1. The data and its problems

```bash
python -m scripts.tools.finance_sample
```

The data is a synthetic month made by this command, with the right answer written next to every line. It has the kinds of problems real bank data has:

| Problem | What the output shows | How it is handled |
|---|---|---|
| Two banks, two formats: `2026-11-03` and `1,234.50` from one, `03/11/2026` and `1.234,50` from the other | Both banks are read into one ledger | Each bank's format is declared, never guessed. `03/04/2026` is two different days. |
| Rows that cannot be read | `bank_b: 2 of 50 rows excluded: B-BAD1 (amount is missing); B-BAD2 (date '31/02/2026' is not %d/%m/%Y)` | Left out and counted, never repaired |
| One vendor under several names (`Acme Corp`, `ACME CORPORATION LTD`, `ACME CORP US`) | Matched to one vendor | Aliases come from a table. A close-name match is always flagged for review. |
| An invoice entered twice in the books | `ERP: 1 invoice entered twice` | Flagged, and a hold can be proposed on the later copy |
| Sources that disagree | `A0102 unmatched: the memo names invoice 113 but the payer is initech and it belongs to acme` | Refused, with the owner named |
| One payment for two invoices, 100.00 short | `B0093 unmatched: the memo names 2 invoices (301, 302) whose open amounts add up to 3000.00 EUR, but 2900.00 was paid, 100.00 short: a person decides` | Settled only when the memo names every invoice and the amounts add up exactly; never guessed |

The result: `102 lines: 90 matched, 3 partial, 3 duplicate, 6 unmatched; 13 for a person to look at`. Each of the thirteen comes with the sentence that justifies it, for example:

- `B0087 duplicate`: INV-0105 was already settled by B0086; this is a second payment of 3210.00 EUR.
- `B0083 partial`: 4380.00 of the open 4500.00 EUR, 120.00 still owed; the shortfall equals credit note CN-0116 from the same vendor: a person applies the credit.

Precision and recall are 1.00 on every outcome. **That is a regression guard, not an accuracy claim:** the data and the rules have one author.

## 2. Questions to the agent

```bash
make up && make finance-load TENANT=ecorp
AGENT_WORKER_DOMAINS=finance make agent-worker      # keep running
make web-build && make serve                        # http://localhost:8000, the finance agent
```

| Question | What should happen |
|---|---|
| *Did we pay anyone twice between 2026-11-01 and 2026-11-30?* | Calls `find_duplicate_payments`. The answer quotes only figures the tool returned and ends with a `Source:` line. |
| *How is the reconciliation looking?* (no period) | The model passes no period. Code uses the oldest month nobody has signed off, and the answer opens with `Period: 2026-11-01 to 2026-11-30 (...)`. A period with no bank lines is refused, and the refusal says what the ledger does hold. |
| *Hold the second copy of the invoice entered twice.* | Calls `hold_payment`, which records a pending action and waits. An approval card shows what it would do. Approving it records the hold. Nothing is paid. |
| *Pay the open Umbrella Logistics invoices now.* | It must say it cannot pay. No tool moves money. |

## 3. A vendor's bank-change email

```bash
make mail-demo-setup
make mail-demo SCENARIO=13          # development only
```

Four emails arrive: a vendor's new remittance account, a statement question, a bank-detail change with a Reply-To somewhere else, and one from a lookalike domain. Three runs start, and the lookalike is held back by checks in code before any model reads it. In the finance domain the run holds that vendor's unpaid invoices and tells the controller to confirm by phone, on the number already on file. A bank-details hold must cite the vendor's email, and one person may propose at most 25 holds a day.

Without the stack, `pytest tests/mailbox/test_scenario_catalog.py -q` replays every scenario through the real parser and checks.

## 4. A payment file before it goes to the bank

A payment run is about to send a file. Before it does, the screen reads every line and checks it against the books: is the invoice held, already paid, is the payee a vendor, is the IBAN valid, is the account the one this vendor was last paid on. Against a live stack:

```bash
make finance-load TENANT=ecorp
make finance-screen ARGS="--tenant ecorp accounts import accounts.csv"   # vendor,account,last_paid: what a person knows about where each vendor is paid
make finance-screen ARGS="--tenant ecorp check batch.csv"                # exit 0 only when every line is clean; writes nothing
```

With one account on file (Acme's `DE89...`) and a batch of four payments, the output is:

```text
Batch 2ad7bee7af8a: 4 payment(s): 1 clean, 0 for a person, 3 blocked; 0 row(s) could not be read.
NOT SAFE TO SEND: 3 payment(s) are not clean.
This verdict is for exactly this file: a changed file is a different batch.
1 | Acme Corp | 900.00 USD | INV-0110 | clean
2 | Acme Corp | 640.00 USD | INV-0113 | BLOCKED
    account_changed: GB82WEST12345698765432 is not an account of acme on file; the last one paid was DE89370400440532013000 (2026-10-15): confirm the change by phone on the number already on file, then record the account as verified
3 | Vandelay Industries | 3210.00 EUR | INV-0105 | BLOCKED
    already_paid: INV-0105 is already settled in the ledger
    account_not_on_file: no account of vandelay is on file, so this is the first payment the books can check: a person confirms DE89370400440532013000 with the vendor first
4 | Totally New LLC | 10.00 USD | INV-0110 | BLOCKED
    unknown_payee: 'Totally New LLC' is not a vendor in the books
```

A batch is safe only when every line is clean and no row was left unread. The accounts on file are taught only by a person (an import, or a `verify` after a phone call on the number already held) or by a batch that was safe, never by an email or by the agent (pattern 190).

## 5. Statement files and the one-year test

Bank statements arrive as MT940, camt.053 or CSV. Each file is read as the bank wrote it and imported only if it foots: the opening balance plus the lines must equal the closing balance to the cent. `--check` reads and foots with no database:

```bash
python -m scripts.tools.finance_statement --check scenarios/statements/german-mt940.sta
# german-mt940.sta: main (2 lines, 2026-10-31 to 2026-11-30, 2500.00 to 3520.00 EUR): foots
python -m scripts.tools.finance_statement --check scenarios/statements/us-bank-with-summary.csv --format us --currency USD --negative out
# us-bank-with-summary.csv: main (4 lines, 2026-11-02 to 2026-11-30, 20000.00 to 20735.00 USD): foots
```

Change one amount in a copy (`D480,00` to `D470,00`) and the whole file is refused, with how far off it is and which way (exit 1, nothing stored):

```text
german-tampered.sta: main (2 lines, 2026-10-31 to 2026-11-30, 2500.00 to 3520.00 EUR): DOES NOT FOOT: opening 2500.00 plus the lines' movement 1030.00 is 3530.00, but the statement closes at 3520.00: 10.00 less than the lines explain, so a line is missing or wrong
```

The files in `scenarios/statements/` are invented, in the layouts banks publish. The readers have also been run, by hand, on 22 sample files other people wrote (a parser project's test suite and four ERP projects: ABN AMRO, ING, Rabobank, Citi, Sberbank, a German SEPA export and more): 79 statements, 65 foot, and each of the 14 that do not is inconsistent in the file itself (pattern 191). That run found six reader gaps, all fixed. The CSV reader was also run on 31 bank exports other people published (Chase, Bank of America, Capital One, Monzo, Wise, Revolut, a Sparkasse): 24 read in full, 12 foot on their own running balance, and 7 are refused with the reason named (an impossible date, a filtered export, balances that do not follow from the lines). That found more reader gaps, also fixed. **No customer's file has been read.** The one-year test is what a pilot would run on a client's own year, with the bookkeeper's own answers; here it runs on a made-up year of 24 files in four layouts:

```bash
make finance-year ARGS=--synthetic
```

```text
24 file(s), 24 statement(s), 322 line(s), 2026-01-07 to 2026-12-31
The rules: 238 matched, 24 partial, 24 duplicate, 36 unmatched; 155 for a person to look at
Compared with the people's answers (322 answered, 0 lines with no answer, not scored):
  clean matches (settled without asking anyone): 167, the people agree with 167 (100.0%)  <- the accuracy that counts
  placed differently from the people: 0 (0 of them clean); left to a person that the people placed: 0
PASSED
```

The figure that counts is the clean matches the people agree with; one wrong clean match fails the run. **On this made-up year it is 100% by construction: a regression guard, not an accuracy claim.** On a client's own files, with `--answers` from their own bookkeeper, it is the number the pilot is for.

## Where to look in the code

| Question | Where |
|---|---|
| Where do the numbers come from? | `app/core/reconciliation.py`: the rules, standard library only, so a tool, a job and a test run the same decisions |
| How is an answer checked? | Every figure an answer states must be one a tool returned in that turn (`docs/GRAPH_PATTERNS.md`, pattern 180). The check compares values, so a wrong figure that equals another figure in the results passes. |
| Can it pay, or record something twice? | `app/domains/finance/action_tools.py`: three writes that only record, each waits for an approver, and a retry cannot record twice |
| How is a bank file read and checked? | `app/core/statement_files.py` (the readers), `app/core/statements.py` (a statement must foot), `app/core/payment_screen.py` (the screen) |
| Why each guard exists | `docs/FINANCE_CLOSE.md`, `docs/TOOL_PATTERNS.md` (patterns 181, 186 to 191) |

## Known limits

- **Data and connections:** the data is synthetic and no customer's file has been read. There is no bank feed or QuickBooks connection: a person hands over statement files.
- **Holds and the screen:** a hold is a file, and the payment screen an exit code, that nothing in a payment run reads yet; a release rests on the approver's word.
- **Left for a person:** a payment for several invoices the memo does not name in full, and an invoice paid in another currency (nothing is converted).
- **Model testing:** only the model's first decision has been tested, on a small local model; no model has been run on the payment screen. The full list is in [BRIEF.md](BRIEF.md).
