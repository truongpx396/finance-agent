<div align="center">

<h1>💼 finance-agent</h1>

<h3>A month-end close assistant that never does the arithmetic</h3>

<p>Matches a bank's lines to the ERP's invoices, finds payments made twice and gives an accountant a worklist of what no rule could place.<br/>
Deterministic code computes every figure, a model explains the exceptions, and a person approves every change.</p>

[![CI](https://github.com/truongpx396/finance-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/truongpx396/finance-agent/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)](#-quickstart)
[![Stack](https://img.shields.io/badge/Stack-LangGraph%20%C2%B7%20LiteLLM%20%C2%B7%20Postgres%20%C2%B7%20FastAPI-1f6feb)](#-the-runtime-underneath)
[![Isolation](https://img.shields.io/badge/Isolation-multi--tenant-8250df)](#-safety-model)
[![Writes](https://img.shields.io/badge/Writes-human--in--the--loop%20%2B%20exactly--once-d1242f)](#-safety-model)

</div>

> **Where this repository comes from.** `finance-agent` started as a copy of [graph-agent-core](https://github.com/truongpx396/graph-agent-core) at
> `09b64578` (2026-12-10) with its full commit history, and adds a finance domain on the same runtime. A `(#N)` in a commit message from before that date is a
> pull request **of graph-agent-core** (`https://github.com/truongpx396/graph-agent-core/pull/N`); pull requests here start again at #1. [docs/ORIGIN.md](docs/ORIGIN.md)
> says what was and was not carried over and how to take later upstream fixes.

* * *

## ▶️ Run the demo

The one-page brief is [docs/BRIEF.md](docs/BRIEF.md). What each part of the demo shows, and the problems planted in its data, are in [docs/DEMO.md](docs/DEMO.md).

```bash
# 1. The data and its problems. Needs only Python 3.13 and no services.
pip install -r requirements.txt
python -m scripts.tools.finance_sample      # unreadable rows, an invoice entered twice, 102 lines decided, 13 for a person

# 2. Ask the agent. Needs Docker and a model (see Quickstart below).
cp .env.example .env && make up
make finance-load TENANT=ecorp
AGENT_WORKER_DOMAINS=finance make agent-worker   # keep running, then in a second terminal:
make web-build && make serve                     # http://localhost:8000, pick the finance agent

# 3. A bank statement must foot, and a year of them is scored. Needs only Python 3.13.
python -m scripts.tools.finance_statement --check scenarios/statements/german-mt940.sta   # foots, or says how far off it is
make finance-year ARGS=--synthetic               # 24 statement files, 322 lines, scored against known answers

# 4. The ERP's bills are read one row per bill and nothing is guessed. Needs only Python 3.13.
make finance-invoices ARGS="--check --invoices scenarios/ledger/bills-us.csv --format us --currency USD"   # 4 invoices, 1 credit note, 1 row it will not read, 3 left out
```

Ask: *Did we pay anyone twice between 2026-11-01 and 2026-11-30?* · *How is the reconciliation looking?* · *Hold the second copy of the invoice entered twice.*

## 🎯 What it is for

At month end a finance team matches every line of the bank statement to an invoice in the ERP. Most lines clear on an exact rule; the rest (a payer who wrote `42` for `INV-0042`,
a payment short of its invoice, one transfer for two invoices, the same bill paid twice) eat the accountants' days. This project reads a tenant's ledger and tells an accountant or a
controller where a period stands and what needs a person.

The one rule the design is built around: **the model never produces or changes a number.** A typed tool computes each figure from the ledger with rules a person can read; the model
chooses the tool, quotes what it returns with its source, and explains the exceptions. What it cannot place stays `unmatched` for a person. Its only writes record a decision a person approved (a match for the books, a hold on a payment); it
never pays, posts to an ERP or changes where a vendor is paid.

```text
question ──► model picks a typed, read-only tool ──► tool reads the tenant's ledger ──► app/domains/finance/rules/reconciliation.py decides each line
   ▲                                                                                              │
   └── answer quotes the tool's figures and its `Source:` line ◄── counts, amounts per currency, a reason per line ◄┘
```

## 📋 Status

| | |
|---|---|
| **Built** | The matching core ([app/domains/finance/rules/reconciliation.py](app/domains/finance/rules/reconciliation.py)) · a seeded month with a known answer for every line ([scripts/tools/finance_sample.py](scripts/tools/finance_sample.py)) · the finance module: ledger port, Postgres store and schema, four read-only tools, a month-end playbook (skill), two approved writes that only record (`hold_payment`, `release_hold`) in a pending-actions table, a payment-batch screen (a CSV or pain.001 file checked line by line against the books; a changed vendor account is blocked until a person confirms it by phone), bank statement files (MT940, camt.053, CSV) imported only when they foot, the ERP's invoice and vendor files read one row per bill with nothing guessed, the one-year test (`make finance-year`), the nightly close as a system run, and vendor bank-detail mail routed to a playbook that only holds payments · an output check that every figure in an answer is one a tool returned ([pattern 180](docs/GRAPH_PATTERNS.md)) · tests for each |
| **Not built yet** | Anything that reads the pending-actions table (a payment run that ignores it pays a held invoice; no job posts a recorded match or lifts a hold) · a real model's behaviour on any of it · an ERP or live bank-feed connector (a statement *file* is read: MT940, camt.053, CSV) |
| **Not claimed** | Accuracy on a real bank's data (see [what the score shows](#what-the-score-does-and-does-not-show)) · a real ERP or live bank-feed integration (a person hands over the files) · a customer's bank file: the statement readers were built on invented content in the layouts banks publish, then run on 22 other people's sample files (65 of 79 statements foot; the rest are inconsistent in themselves), and the CSV reader on 31 public CSV exports (24 read in full, 12 foot on their own balances) · an ERP's own export: the invoice reader was run on public bill files (Oracle payables reports and others), not on a QuickBooks or Xero export |

The reasoning, the planted problems and the open gaps are in [docs/FINANCE_CLOSE.md](docs/FINANCE_CLOSE.md).

## 🧮 How a line is decided

`reconcile` pairs each bank line with an invoice by an invoice number in the memo (`INV-0042`, `0042`, `42` and `PMT ACME INV 42` are one invoice), a vendor name from a table a person can
read and correct, and an exact amount. Every decision carries the sentence that justifies it, and anything it cannot settle is left for a person.

| Outcome | Meaning |
|---|---|
| `matched` | Number and amount agree, for one invoice or for several the memo names whose open amounts add up to the payment exactly. Flagged for review when the payer's name was only *close* to one in the vendor table |
| `partial` | Less than the open amount: the rest is still owed. The reason is a hint for a person to confirm, never a settlement: the shortfall equals a credit note of the vendor's, or is 1, 2, 3 or 5% of the invoice (an early-payment discount) |
| `duplicate` | A second payment of an invoice already settled, or one of the same amount to a vendor within 14 days with no invoice number ("possibly a second payment of it") |
| `unmatched` | No rule could place it: a transfer for several invoices that does not add up (the reason gives the difference), two open invoices of one amount, an overpayment, a payer other than the invoice's vendor, an unknown payer |

The seeded month plants the problems real statements have, and the cleaning step reports what it left out (`bank_b: 2 of 48 rows excluded: B-BAD1 (amount is missing); …`) instead of repairing it:

| Planted | Handled by |
|---|---|
| Two banks, `2026-11-03` and `03/11/2026`, `1,240.50` and `1.240,50` | A per-source format table, written down; never guessed |
| Yen amounts with no decimals; euro and dollar vendors in one month | Currency exponents; totals per currency, never added across |
| `ACME CORP`, `ACME CORPORATION LTD`, `ACME CORP US`, a misspelt `GLOBEX GERMNY` | The vendor table, then a close-match fallback that is flagged for review |
| A memo the bank cut to `INV 00`; a payment with no invoice number | Vendor plus exact amount, only when one open invoice fits |
| The same bill entered twice in the ERP (`INV-0114` and `114`); a bill paid twice, once with no invoice number | `find_duplicate_invoices`; the `duplicate` outcome |
| Two invoices of one year and one amount (`INV-2026-0114`, `INV-2026-0115`) | The whole number is the reference, so the year is never the number |
| A payment 2% short; a payment short by a credit note | `partial` with the likely reason as a hint; the invoice stays open |
| A payment naming another vendor's invoice | Refused, with the owner named |

### What the score does and does not show

`python -m scripts.tools.finance_sample` prints precision and recall per outcome on the seeded month: 1.00 on all four. **That is a regression guard, not an accuracy claim.** The data was written
by the same hand as the rules, so it shows the rules still do what they were written to do. What would measure accuracy is a pilot that runs beside the team's manual reconciliation for one close and counts where the two disagree.

## 🛠️ The tools

All five are `read_only`, tenant-scoped, take a period, a vendor or a batch id (never a query), and end with a `Source:` line naming the tables, the period and the row counts. Text a payer or a bank wrote (a name, a memo,
the reason a row was refused) is returned inside the untrusted frame.

| Tool | Answers |
|---|---|
| `reconciliation_summary(start, end)` | How the period stands: lines per outcome, the amount in unmatched and duplicate lines per currency, rows excluded, invoices entered twice |
| `list_exceptions(start, end, kind)` | The lines a person should look at, each with the sentence that says why (at most 25; the count says how many) |
| `find_duplicate_payments(start, end)` | Payments made a second time, the first payment, the amount that may be recoverable, and the ERP double entries |
| `vendor_position(vendor)` | One vendor's invoices (settled, part-paid, open) and what is still owed per currency |
| `screen_payment_batch(batch_id)` | A payment batch a person submitted, checked line by line against the books: a held or already-paid invoice, an unknown payee, an account that is not the one last paid; says whether the batch is safe to send |

The skill [month-end-reconciliation](app/domains/finance/skills/month-end-reconciliation/SKILL.md) turns the first four into a worklist for the controller; [payment-batch-screen](app/domains/finance/skills/payment-batch-screen/SKILL.md) is the system run that explains a batch that is not safe.

## 🚀 Quickstart

**No services needed** (Python 3.13):

```bash
pip install -r requirements.txt
python -m scripts.tools.finance_sample              # the data-quality report, the decisions and the score
pytest tests/domains/finance/rules/test_reconciliation.py tests/domains/finance tests/scripts/tools/test_finance_sample.py
```

**The agent itself** needs the stack: Docker with Compose, a native [Ollama](https://ollama.com) (the gateway reaches it at `host.docker.internal:11434`), and for the web page Node 22.
The dev chat model is hosted (a Google AI Studio key in `.env`; `CHAT_MODEL=chat-backup` runs a local model instead).

```bash
cp .env.example .env                                # then the keys it asks for
make up                                             # Postgres, Redis, Qdrant, LiteLLM, Langfuse, ...
# `make up` also adds the fin_* tables to a database that already existed; `make appdata-migrate` does only that
make finance-load TENANT=ecorp                      # adds the seeded month to that tenant's ledger, deleting nothing (ARGS=--replace swaps it)
make finance-export ARGS="holds --tenant ecorp"      # the open holds as CSV, for the payment run to skip
make finance-screen ARGS="--tenant ecorp check batch.csv"  # screen a payment file (CSV or pain.001) before it goes to the bank: writes nothing, exit 1 when it is not safe
make finance-invoices ARGS="--check --invoices bills.csv --currency USD --format us"   # read the ERP's invoices (one row per bill) and say what they hold: no database (drop --check and add --tenant ecorp to load them; --vendors adds the vendor list)
make finance-statement ARGS="--check nov.sta"      # read a bank statement file (MT940, camt.053, CSV) and say whether it foots: no database, nothing stored (drop --check and add --tenant ecorp to import it)
make finance-year ARGS=--synthetic                  # the one-year test on a made-up year; on your own: ARGS="--statements *.sta *.xml --invoices inv.csv --vendors v.csv --answers a.csv"
make finance-batch ARGS="batch.csv --by maya --dry-run"  # the same, for the team: keeps it, tells Slack and the web client, starts the screening run (drop --dry-run)
make finance-close ARGS=--dry-run                   # what the nightly close would start (needs the mail watcher's service account and SYSTEM_RUN_DOMAINS to name finance)
AGENT_WORKER_DOMAINS=finance make agent-worker      # keep running; a second terminal for the rest
make web-build && make serve                        # the web page and API at http://localhost:8000; pick the finance agent
# or the terminal:  AGENT_DOMAIN=finance make chat
```

Then ask, for example: *How does the bank reconciliation for 2026-11-01 to 2026-11-30 stand?* · *Did we pay anyone twice in November?* · *Work the November close into a worklist for the controller.*
Behind the front door, `STAFF_ROLES` decides who may open a team assistant such as this one ([.env.example](.env.example)).

## 🔒 Safety model

From the [constitution](.specify/memory/constitution.md), whose non-negotiable principles are tenant isolation, mandatory approval and exactly-once side effects. They matter more here than in a chatbot,
because the data is a company's bank lines.

- 🏢 **Tenant isolation fails closed.** The tenant comes from the verified request, never from message text or a tool argument; every `fin_*` statement names it, and a test proves another tenant's agent reads nothing.
- ✋ **Approval is mandatory.** Every tool declares `read_only`, `mutating` or `outward`; a write or an outward call pauses for a person. The finance reads are `read_only`; `hold_payment` and `release_hold` are `mutating`, wait for an approver, and are never auto-approvable.
- 1️⃣ **A write happens once.** Mutating tools run through `app/core/tool_idempotency.py::idempotent` and a row-level unique key, so a retried or replayed call posts nothing twice. A match or a hold is also keyed by the decision itself (kind, invoice, line), so a replayed turn under a new call id records nothing new.
- 🪪 **A bank-detail email never changes where a vendor is paid.** The watcher's fraud checks run first; the playbook only holds the vendor's unsettled invoices and tells the controller to confirm by phone on the number already on file. No tool edits a vendor.
- 🔢 **Figures come from tools.** An answer that states a number no tool returned this turn is sent back, and replaced if it repeats; the tools add up amounts per currency, so a total is a result and not a guess.
- 🧾 **Text from outside is data.** A bank memo or a payer's name is framed as untrusted before the model sees it, and a test plants a closing tag in a memo to prove it cannot end the frame.

## 🧱 The runtime underneath

The finance domain is a plug-in to a general runtime inherited from graph-agent-core: one LangGraph graph (`app/agent/graph/`), a domain's tools and prompt supplied as a manifest and a plugin
(`app/ports/outbound/domains.py`), ports and adapters for every external system (`app/ports/`, `app/adapters/`, wired in `app/bootstrap.py`), a Redis Streams queue with stateless workers, LiteLLM as the
only model gateway, Postgres for the app's data, Langfuse and OpenTelemetry for traces, FastAPI plus a React web client, and a Go edge-auth front door (`services/authlimit/`). The rings, the ports and the tests that
enforce the dependency rule are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); the whole system as diagrams is [docs/ARCHITECTURE_DIAGRAMS.md](docs/ARCHITECTURE_DIAGRAMS.md).

The four example domains it shipped with (`ecorp`, `support`, `ops`, `sales`) are still in `app/domains/` and run on the same graph; they are not part of this project's scope, and this README does not document them.
Their features (retrieval, Telegram and Slack approvals, the MCP gateway, the team mailbox, billing) are in the files [docs/README.md](docs/README.md) maps.

## ✅ Testing

| Tier | Command | Needs |
|---|---|---|
| Hermetic (the CI gate) | `make test` | nothing |
| Lint, types | `make lint` · `make typecheck` (`mypy --strict`) | nothing |
| Integration | `make test-integration` | Docker (testcontainers) |
| Live | `make test-live` | Docker, a model, the full stack |

A bug fix lands with a regression test that fails without it. The seeded month is the finance tests' one source of truth: change a rule and `tests/scripts/tools/test_finance_sample.py` says which line's answer moved.

## 📁 Where things are

| Path | What |
|---|---|
| `app/domains/finance/rules/reconciliation.py` | The matching rules: pure, standard library only |
| `app/domains/finance/` | The module: `ports.py` (the ledger port), `store.py` (Postgres), `usecases.py`, `tools.py`, `display.py`, `prompt.md`, `domain.py`, `skills/` |
| `postgres-init/39-finance-ledger.sql` · `42-finance-ledger-dimensions.sql` · `43-finance-statements-and-periods.sql` · `44-finance-actions-lifecycle.sql` · `45-finance-payment-screen.sql` | The `fin_*` tables, the direction, account, kind and dates added to them, the bank statements and signed-off months, what an action records when it is released or carried out, and the vendor accounts and submitted batches the payment screen uses (re-runnable; `make appdata-migrate` applies them to an existing database) |
| `scripts/tools/finance_sample.py` · `finance_load.py` · `finance_period.py` · `finance_export.py` · `finance_screen.py` | The seeded month and its score · the loader (`make finance-load`) · a month's sign-off (`make finance-period`) · what the payment run reads (`make finance-export`) · the payment-batch screen and the vendor accounts it compares with (`make finance-screen`) |
| `app/domains/finance/rules/statement_files.py` · `app/domains/finance/statement_import.py` · `scripts/tools/finance_statement.py` · `finance_year.py` · `scenarios/statements/` | The MT940, camt.053 and CSV readers · the check that a file foots before it is stored · `make finance-statement` and `make finance-year` · bank files in real layouts (invented content) |
| `app/domains/finance/rules/ledger_files.py` · `app/domains/finance/ledger_import.py` · `scripts/tools/finance_invoices.py` · `scenarios/ledger/` | The ERP's invoice and vendor files read one row per bill, nothing guessed · `make finance-invoices` · files in the shapes real exports take (invented content) |
| `tests/domains/finance/rules/test_reconciliation.py` · `tests/domains/finance/` | The rules, one trap each · the store, use cases and tools |
| `docs/FINANCE_CLOSE.md` · `docs/FINANCE_DATA.md` · `docs/ORIGIN.md` | What is built and what is not · the data by kind: where it comes from, how it is handled, where it goes · where this repository comes from |

## 🚧 Known gaps

- The agent has not been run against a live model on the finance tools; the tests drive them directly. `make prompt-check` and a live run are the check for the prompt and the tool descriptions.
- Matching is exact-amount and vendor-name based. Not covered: one payment for several invoices with no numbers in the memo (the amount is named as a hint, never settled), an invoice split across payers, conversion between invoice and payment currency, fuzzy matching of memos.
- Nothing reads the pending-actions table yet, so a hold blocks nothing until a payment run does; there is no tool or job that lifts one. The classifier's choice of `vendor_billing` is scripted in the mail-catalog replay and unmeasured against a model.
- The ledger's invoices and vendors are read from files a person exports from the ERP (`make finance-invoices`, pattern 192; Oracle's payables report was read on five real files, QuickBooks's and Xero's layouts were not checked against a real export). A bank's statement file is read (MT940, camt.053, CSV; pattern 191) and must foot, but there is no live connector (BAI2, Plaid, a bank's API, QuickBooks Online, NetSuite, Xero); a pilot's first step is one of them, read-only, and `make finance-year` on the team's own year is how its accuracy is first counted. The readers have been run on 22 other people's MT940 and camt.053 files and 31 public CSV exports (pattern 191) but on no customer's file.
- One tenant's whole ledger is decided on each call. Fine for a month of a mid-size company; a year of a large one would want the decisions stored.

## 📚 Further reading

[docs/FINANCE_CLOSE.md](docs/FINANCE_CLOSE.md) (this project) · [docs/ORIGIN.md](docs/ORIGIN.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/GRAPH_PATTERNS.md](docs/GRAPH_PATTERNS.md) (the graph, each pattern with the bug that motivated it) ·
[docs/TOOL_PATTERNS.md](docs/TOOL_PATTERNS.md) · [docs/ACCESS_PATTERNS.md](docs/ACCESS_PATTERNS.md) · [docs/README.md](docs/README.md) (the map of every pattern) · [.specify/memory/constitution.md](.specify/memory/constitution.md) · [deploy/README.md](deploy/README.md) (the runbook)
