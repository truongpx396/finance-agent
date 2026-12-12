# Demo walkthrough

This page says what the demo shows and how to run each part yourself. The customer and the problem are in [BRIEF.md](BRIEF.md).

| Part | Needs | State |
|---|---|---|
| 1. The data and its problems | Python 3.13, nothing running | Run on 2026-12-12 on `main`; the output below is copied from it |
| 2. Questions to the agent | `make up` and a model | The first decision of each question is checked by `make prompt-check` (11 of 13 cases pass on a local 7B model). Not yet run end to end on the hosted model. |
| 3. A vendor's bank-change email | `make up`, Mailpit and a model | The replay of the email scenarios passes in CI. Not yet run live. |

## 1. The data and its problems

```bash
python -m scripts.tools.finance_sample
```

The data is a synthetic month made by this command, with the right answer written next to every line. It has the kinds of problems real bank data has:

| Problem | What the output shows | How it is handled |
|---|---|---|
| Two banks, two formats: `2026-11-03` and `1,234.50` from one, `03/11/2026` and `1.234,50` from the other | Both banks are read into one ledger | Each bank's format is declared, never guessed. `03/04/2026` is two different days. |
| Rows that cannot be read | `bank_b: 2 of 48 rows excluded: B-BAD1 (amount is missing); B-BAD2 (date '31/02/2026' is not %d/%m/%Y)` | Left out and counted, never repaired |
| One vendor under several names (`Acme Corp`, `ACME CORPORATION LTD`, `ACME CORP SG`) | Matched to one vendor | Aliases come from a table. A close-name match is always flagged for review. |
| An invoice entered twice in the books | `ERP: 1 invoice entered twice` | Flagged, and a hold can be proposed on the later copy |
| Sources that disagree | `A0094 unmatched: the memo names invoice 113 but the payer is initech and it belongs to acme` | Refused, with the owner named |

The result: `94 lines: 85 matched, 1 partial, 2 fee_netted, 1 duplicate, 5 unmatched; 10 for a person to look at`. Each of the ten comes with the sentence that justifies it, for example:

- `B0087 duplicate`: INV-0105 was already settled by B0086, so this is a second payment.
- `B0088 unmatched`: the memo names 2 invoices, and a payment covering several is split by a person.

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

## Where to look in the code

| Question | Where |
|---|---|
| Where do the numbers come from? | `app/core/reconciliation.py`: the rules, standard library only, so a tool, a job and a test run the same decisions |
| How is an answer checked? | Every figure an answer states must be one a tool returned in that turn (`docs/GRAPH_PATTERNS.md`, pattern 180). The check compares values, so a wrong figure that equals another figure in the results passes. |
| Can it pay, or record something twice? | `app/domains/finance/action_tools.py`: three writes that only record, each waits for an approver, and a retry cannot record twice |
| Why each guard exists | `docs/FINANCE_CLOSE.md`, `docs/TOOL_PATTERNS.md` (patterns 181, 186, 187) |

## Known limits

- **Data and connections:** the data is synthetic. There is no bank feed or QuickBooks connection.
- **Holds:** a hold is a file that nothing enforces yet, and a release rests on the approver's word.
- **Left for a person:** one payment for several invoices, and an invoice paid in another currency.
- **Model testing:** only the model's first decision has been tested, on a small local model. The full list is in [BRIEF.md](BRIEF.md).
