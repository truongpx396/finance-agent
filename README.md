<div align="center">

<h1>💼 Finance Agent</h1>

<h3>A payment-control agent that never does the arithmetic</h3>

<p>Checks the payments a bookkeeping firm makes for its clients, every day: before money leaves, at the payment run, and against the bank afterwards.<br/>
Code computes every figure, a model explains and proposes, and a person approves every write.</p>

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

## 💼 What it does, in plain words

A bookkeeping firm pays vendor bills for its clients. Money goes wrong in three ways: to the **wrong account** (a fake "we changed our bank details" email), **twice**, or with **no proof** anyone checked. This agent sits in front of the payment and works across what the firm already has: the client's **bills** (an export from QuickBooks or Xero), the **vendor list**, the vendors' **emails** and the **bank statement**.

| When | What comes in | What the agent does | What comes out |
|---|---|---|---|
| **Any time** | A vendor emails "our bank account has changed" | Holds that vendor's unpaid bills and lists the phone numbers the firm had *before* the email, so a person can call the vendor on one of those | A hold, then a recorded call, then a release by a second person |
| **Payment day** | The bills and vendor list, and a request: "prepare the payment run for everything due by 15 December" | Leaves out held and already-paid bills, checks each payment against the books and the vendor's last-paid account, and writes the rest as one bank file | A **bank file** (SEPA or NACHA). A person uploads it to the bank and the client's signatory approves it there. Nothing is sent from here |
| **A day or two later, and every night** | The **bank statement**: what really left the account | Traces each payment out to the run that asked for it and the account it asked for, and matches bank lines to bills | A **worklist**: paid, part-paid, paid twice, paid outside any run, sent to another account, or left for a person |
| **Whenever asked** | "Show me the record for this hold" | Assembles it from what was recorded | An **evidence page** (or CSV): the email and when it arrived, who phoned which number and what the vendor said, who lifted the hold and why |

Everything arrives as files a person drops in a folder, plus a read-only mailbox. There is no live QuickBooks or bank connection yet.

**What a firm gets**

- **The wrong-account payment is stopped, not only flagged.** For the payments the firm prepares, lifting a hold takes a recorded call to a number the firm already had, and a second person.
- **The cross-checking on payment day is done by code.** Books, vendor list, open holds and last-paid accounts are checked together, and the bank file holds only the payments that passed.
- **What a bookkeeper watches every day is on one list:** what is on hold and why, what was paid twice, what left the bank that no run asked for, what nobody could place.
- **Proof for the managing partner or an insurer,** per hold. It is assembled from the records, not signed.
- **Nothing is made up and nothing moves on its own.** Code computes every figure, a person approves every write, and the agent never pays, posts to the ERP or contacts a vendor.

**Two words that mean different things here.** A **payment run** is one batch of vendor payments paid together. A person asks for it when they pay (weekly is common, the firm decides) and it becomes one bank file. A **run of the agent** is one automatic session started by an event (an email, a statement, the nightly check): it reads and proposes, and pays nothing.

## ▶️ Run the demo

The one-page brief is [docs/BRIEF.md](docs/BRIEF.md). The demo shows the agent's work, not the files: a vendor's bank-change email held until a call is recorded, payment day written as a bank file, and what actually left the bank traced back to it. It is started by events (an email, a person's question, a bank statement), not commands. What runs, in what order, and what has and has not been checked is [docs/DEMO.md](docs/DEMO.md).

```bash
# With no stack and no model (Python 3.13 only): the whole story's logic, through the real use cases.
pip install -r requirements.txt
pytest tests/domains/finance/test_the_demo_story.py -q
python -m scripts.tools.finance_statement --check scenarios/statements/german-mt940.sta   # a statement must foot, or it says how far off it is

# The live demo: the containers do the work (see docs/DEMO.md, "Setup, once").
make up-app && make front-door-up && make mail-demo-setup
#   set MAIL_WATCH_*, ENABLED_DOMAINS, SYSTEM_RUN_DOMAINS and FINANCE_PAYER_* in .env first, and `make ingest`: docs/DEMO.md, "Setup, once"
make finance-demo-files && make finance-demo-accounts && make finance-jobs-up
#   then drop files in the RustFS console (http://localhost:9001/rustfs/console/), run `make mail-demo SCENARIO=13`, and talk to the agent on the web page.
```

Ask: *Prepare the payment run for everything due by 15 December.* · *Did anything leave the bank that no run asked for?* · *Give me today's worklist.*

**The demo's data has the problems real files have, and each is dealt with** (the full table is in [docs/DEMO.md](docs/DEMO.md)):

- **Rows that are not bills, and a bill with no number.** The bill export is shaped like a real one (a title above the header, `1.240,00`, a voided bill and a total line among the bills). The reader leaves out what is not a bill and says each row, keeps the bill with no number rather than guessing one, and the team is told the counts.
- **One bill twice, its number written two ways** (`INV-5001`, `5001`). Compared by their digits they are one bill, and asked whether any bill was entered twice, the agent names the pair.
- **Sources that disagree.** The email's new account and number against the books' account and phone history: the number to call is the one on file before the email, and a phone changed just before is a critical alert.
- **Names that differ.** The bank prints `PAYSTREAM`, the books say `PayStream`; the payment nobody asked for is still found.

What the code cannot place is left for a person, with the reason.

## 🎯 Why it is different

- **One check across the vendor's email, the books and the bank.** A "we changed our bank account" email holds that vendor's unpaid invoices until a callback to a number the firm already had is recorded; the payment run is screened against the books; the bank statement shows what was really paid, and to which account. Payment apps see only the payments made through them, and the ERP's AI sees only one company's books.
- **No made-up numbers.** Plain code computes every figure and verdict. An answer that states a figure no tool returned is sent back ([pattern 180](docs/GRAPH_PATTERNS.md)). What the code cannot place goes to a person.
- **Nothing moves money on its own.** The agent's only writes are a hold, its release, a recorded callback and a payment run (a bank file in the outbox), each approved by a person and recorded exactly once. It never pays, posts to the ERP, changes where a vendor is paid or contacts a vendor.
- **It is not a better matcher.** QuickBooks and Xero match the easy lines and close the month. This agent matches bank lines only to find what a control needs after the money left: a payment no approved run asked for, or sent to another account than the run asked for, an invoice paid twice, and the lines no rule could place.

```mermaid
flowchart LR
  subgraph BEFORE["Before the money leaves"]
    E["Vendor email:<br/>new bank details"] --> H["Hold the vendor's<br/>unpaid invoices"]
    H --> C["Callback to a number<br/>on file before the email"]
    C --> R["Release by a second person,<br/>or the hold stays"]
  end
  subgraph RUN["At the payment run"]
    P["Invoices due, or a batch<br/>from another system"] --> S["Screen against the books<br/>and the open holds"]
    S --> F["Bank file: clean payments only.<br/>A person uploads it, the client's<br/>signatory approves it in the bank"]
  end
  subgraph AFTER["After"]
    T["Bank statement<br/>(must foot, or refused)"] --> X["Trace each payment out to its run<br/>and the account it asked for"]
    X --> O["Outside every run, redirected,<br/>paid twice, or left for a person"]
  end
  H -. "held invoices stay out" .-> S
  F --> T
```

## 📋 Status

| | |
|---|---|
| **Built** | Bank-change email → hold → recorded callback → release, with an evidence page per hold · a phone changed before the bank details is a critical alert · invoice entered twice → hold · payment-batch screen (CSV, pain.001) · a payment run that writes the bank file (SEPA, or NACHA for US dollars) without held or unclean payments · every payment out traced to its run and account · statement files (MT940, camt.053, CSV) that must foot · the ERP's bill export, nothing guessed · a daily worklist, daily or on request · the finance jobs as one container: a file dropped in a folder, the mail watcher and the daily check start on their own
| **Next** | The demo rehearsed on the hosted model · the approver's identity passed to the tools (so "a second person" means whoever approves) · reading vendor changes from QuickBooks, read-only, so a change made there starts the same hold |
| **Not claimed** | Accuracy on real data (no customer file read yet) · a live bank or ERP connection (a person hands over files) · tested behaviour on the hosted model |

What is built and what is not: [docs/FINANCE_CLOSE.md](docs/FINANCE_CLOSE.md). The data: [docs/FINANCE_DATA.md](docs/FINANCE_DATA.md).

## 🔍 Where a number comes from, and when a hold may lift

The two things a reviewer asks first. **A figure is a tool's result, never the model's**, and **a hold is lifted by rule, not by someone saying so**.

```mermaid
sequenceDiagram
  actor Person
  participant Model
  participant Gate as Approval gate
  participant Tool as Tool (plain code)
  participant Ledger as Ledger (Postgres)
  participant Check as Answer check
  Person->>Model: Prepare the payment run for everything due by 15 December
  Model->>Gate: prepare_payment_run (a date or invoice ids, never an amount)
  Gate->>Person: a card saying in words what it would do
  Person->>Gate: approves
  Gate->>Tool: run it, exactly once
  Tool->>Ledger: owed amounts, vendor accounts, open holds
  Ledger-->>Tool: rows
  Tool-->>Model: figures, verdicts, a Source line
  Model->>Check: the answer
  Check-->>Person: sent on, or sent back if it states a figure no tool returned
  Note over Model,Tool: A read-only question (trace_payments, list_exceptions) skips the gate
```

```mermaid
flowchart TD
  A["Someone asks to lift a hold<br/>for changed bank details"] --> B{"A callback recorded<br/>for this email?"}
  B -- no --> N1["Refused: phone a number on file<br/>before the email, then record the call"]
  B -- yes --> C{"Did the vendor confirm<br/>the change?"}
  C -- no --> N2["Refused: the hold stays"]
  C -- yes --> D{"Number on file before the email,<br/>at least 7 days old unless it came with<br/>the first load, and not a swap made<br/>within 30 days before the email?"}
  D -- no --> N3["Refused: that call does not count"]
  D -- yes --> E{"Lifted by someone other than<br/>the person who recorded the call?"}
  E -- no --> N4["Refused: a second person lifts it"]
  E -- yes --> OK["An approver confirms and the release<br/>is recorded with who and why"]
```

## 🧮 How a bank line is decided

This is the matching the *after* check stands on, not the product: it is how the daily check knows a payment was made twice, came short, or cannot be placed. `reconcile` pairs each bank line with an invoice by an invoice number in the memo (`INV-0042`, `0042`, `42` and `PMT ACME INV 42` are one invoice), a vendor name from a table a person can
read and correct, and an exact amount. Every decision carries the sentence that justifies it, and anything it cannot settle is left for a person.

| Outcome | Meaning |
|---|---|
| `matched` | Number and amount agree, for one invoice or for several the memo names whose open amounts add up to the payment exactly. Flagged for review when the payer's name was only *close* to one in the vendor table |
| `partial` | Less than the open amount: the rest is still owed. The reason is a hint for a person to confirm, never a settlement: the shortfall equals a credit note of the vendor's, or is 1, 2, 3 or 5% of the invoice (an early-payment discount) |
| `duplicate` | A second payment of an invoice already settled, or one of the same amount to a vendor within 14 days with no invoice number ("possibly a second payment of it") |
| `unmatched` | No rule could place it: a transfer for several invoices that does not add up (the reason gives the difference), two open invoices of one amount, an overpayment, a payer other than the invoice's vendor, an unknown payer |

The seeded month (`python -m scripts.tools.finance_sample`) plants the problems real statements have: two date and number formats, one vendor spelled several ways, a memo the bank cut short, a bill entered twice and one paid twice, a payment 2% short, a memo naming another vendor's invoice. Unreadable rows are left out and counted, never repaired.

### What the score does and does not show

The seeded month scores 1.00 on every outcome. **That is a regression guard, not an accuracy claim:** the same person wrote the data and the rules. A pilot measures accuracy: `make finance-year` on a client's own year, scored against the bookkeeper's answers.

## 🛠️ The tools

The tools below are `read_only`, tenant-scoped, take a period, a vendor, an invoice or a batch id (never a query), and end with a `Source:` line naming the tables, the period and the row counts. Text a payer or a bank wrote (a name, a memo,
the reason a row was refused) is returned inside the untrusted frame.

| Tool | Answers |
|---|---|
| `reconciliation_summary(start, end)` | How the period stands: lines per outcome, the amount in unmatched and duplicate lines per currency, rows excluded, invoices entered twice |
| `list_exceptions(start, end, kind)` | The lines a person should look at, each with the sentence that says why (at most 25; the count says how many) |
| `find_duplicate_payments(start, end)` | Payments made a second time, the first payment, the amount that may be recoverable, and the ERP double entries |
| `vendor_position(vendor)` | One vendor's invoices (settled, part-paid, open) and what is still owed per currency |
| `screen_payment_batch(batch_id)` | A payment batch a person submitted, checked line by line against the books: a held or already-paid invoice, an unknown payee, an account that is not the one last paid; says whether the batch is safe to send |
| `trace_payments(start, end)` | Each payment out of the bank against the approved payment runs: traced, outside every run, sent to another account than the run asked for, paid twice, or not yet seen |
| `get_hold_evidence(invoice_id)` | One invoice's holds as an evidence record: the email and when it arrived, the number called, who called and what the vendor said, who released the hold and why |

The writes are `hold_payment`, `release_hold`, `record_callback` and `prepare_payment_run`; each waits for a person's approval.

Playbooks: [daily-bank-check](app/domains/finance/skills/daily-bank-check/SKILL.md) (the worklist, nightly or when asked), [payment-batch-screen](app/domains/finance/skills/payment-batch-screen/SKILL.md) (explains a batch that is not safe), [mail-vendor-bank-change](app/domains/finance/skills/mail-vendor-bank-change/SKILL.md) (holds a vendor's invoices after a bank-change email).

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
make finance-export ARGS="holds --tenant ecorp"      # the open holds as CSV, for a payables system that does not read this ledger (a payment run here already skips held invoices)
make finance-screen ARGS="--tenant ecorp check batch.csv"  # screen a payment file (CSV or pain.001) before it goes to the bank: writes nothing, exit 1 when it is not safe
make finance-invoices ARGS="--check --invoices bills.csv --currency USD --format us"   # read the ERP's invoices (one row per bill) and say what they hold: no database (drop --check and add --tenant ecorp to load them; --vendors adds the vendor list)
make finance-statement ARGS="--check nov.sta"      # read a bank statement file (MT940, camt.053, CSV) and say whether it foots: no database, nothing stored (drop --check and add --tenant ecorp to import it)
make finance-year ARGS=--synthetic                  # the one-year test on a made-up year; on your own: ARGS="--statements *.sta *.xml --invoices inv.csv --vendors v.csv --answers a.csv"
make finance-batch ARGS="batch.csv --by maya --dry-run"  # the same, for the team: keeps it, tells Slack and the web client, starts the screening run (drop --dry-run)
make finance-check ARGS=--dry-run                   # what the daily bank check would start (needs the mail watcher's service account and SYSTEM_RUN_DOMAINS to name finance)
AGENT_WORKER_DOMAINS=finance make agent-worker      # keep running; a second terminal for the rest
make web-build && make serve                        # the web page and API at http://localhost:8000; pick the finance agent
# or the terminal:  AGENT_DOMAIN=finance make chat
```

Then ask, for example: *Where do we stand this month?* · *Did we pay anyone twice in November?* · *Give me today's worklist.*
Behind the front door, `STAFF_ROLES` decides who may open a team assistant such as this one ([.env.example](.env.example)).

## 🔒 Safety model

From the [constitution](.specify/memory/constitution.md), whose non-negotiable principles are tenant isolation, mandatory approval and exactly-once side effects. They matter more here than in a chatbot,
because the data is a company's bank lines.

- 🏢 **Tenant isolation fails closed.** The tenant comes from the verified request, never from message text or a tool argument; every `fin_*` statement names it, and a test proves another tenant's agent reads nothing.
- ✋ **Approval is mandatory.** Every tool declares `read_only`, `mutating` or `outward`; a write or an outward call pauses for a person. The finance reads are `read_only`; `hold_payment`, `release_hold`, `record_callback` and `prepare_payment_run` are `mutating`, wait for an approver, and are never auto-approvable; `web_search` and `read_vendor_page` are `outward` and wait for a person too.
- 1️⃣ **A write happens once.** Mutating tools run through `app/core/tool_idempotency.py::idempotent` and a row-level unique key, so a retried or replayed call posts nothing twice. A match or a hold is also keyed by the decision itself (kind, invoice, line), so a replayed turn under a new call id records nothing new, and a payment run is named by a digest of its payments, so preparing the same set twice is one run.
- 🪪 **A bank-detail email never changes where a vendor is paid, and never lifts its own hold.** The watcher's fraud checks run first; the playbook only holds the vendor's unsettled invoices. A hold is released only after a recorded callback to a number the firm had before the email, by a person other than the one who recorded the call; a number that replaced another around the email is never offered as the one to call. No tool edits a vendor or its account.
- 📤 **A file, not a payment.** A payment run writes a bank file with only the payments that passed the screen (held invoices are never in it). A person uploads it and the client's signatory approves it in the bank; nothing here sends it, and the next statement is traced back to the run and the account it asked for.
- 🔢 **Figures come from tools.** An answer that states a number no tool returned this turn is sent back, and replaced if it repeats; the tools add up amounts per currency, so a total is a result and not a guess.
- 🧾 **Text from outside is data.** A bank memo or a payer's name is framed as untrusted before the model sees it, and a test plants a closing tag in a memo to prove it cannot end the frame.

## 🧱 The runtime underneath

The finance domain is a plug-in to a general runtime inherited from graph-agent-core: one LangGraph graph (`app/agent/graph/`), a domain's tools and prompt supplied as a manifest and a plugin
(`app/ports/outbound/domains.py`), ports and adapters for every external system (`app/ports/`, `app/adapters/`, wired in `app/bootstrap.py`), a Redis Streams queue with stateless workers, LiteLLM as the
only model gateway, Postgres for the app's data, an S3-compatible object store (RustFS in dev) for the finance drop folder and the bank file, Langfuse and OpenTelemetry for traces, FastAPI plus a React web client, and a Go edge-auth front door (`services/authlimit/`). The rings, the ports and the tests that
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
| `app/domains/finance/rules/` | The pure rules, standard library only: `reconciliation.py` (matching), `callback.py` (whom to call, who may release), `payment_screen.py`, `payment_run.py` and `nacha.py` (the bank file), `run_trace.py` (payments out traced to a run and an account), `hold_evidence.py` (the evidence record), and the statement and ledger readers |
| `app/domains/finance/` | The module: `ports.py` (the ledger port), `store.py` (Postgres), `usecases.py`, `tools.py` and `action_tools.py` (reads and approved writes), `callbacks.py`, `payment_run.py`, `hold_evidence.py`, `display.py`, `prompt.md`, `domain.py`, `skills/` |
| `postgres-init/39-finance-ledger.sql` · `40-finance-actions.sql` · `43-finance-statements.sql` · `45-finance-payment-screen.sql` · `46-finance-tidy.sql` · `47-finance-callbacks.sql` · `48-finance-payment-runs.sql` · `49-finance-counterparty-account.sql` | The ledger, the holds, the bank statements, the vendor accounts and batches, the vendors' phones and the callbacks, the payment runs; 46 brings an older database to the same shape, 49 adds the account a bank line's money went to (`make appdata-migrate` applies them all) |
| `scripts/jobs/finance_jobs.py` · `finance_drop.py` · `finance_daily_check.py` · `app/adapters/inbound/api/routers/finance.py` | The container that starts the work on its own (`make finance-jobs-up`): the drop folder, the mail watcher, the daily check · the evidence page and CSV of a hold (`GET /v1/finance/holds/{invoice_id}/evidence`) |
| `scripts/tools/finance_sample.py` · `finance_load.py` · `finance_export.py` · `finance_screen.py` | The seeded month and its score · the loader (`make finance-load`) · the open holds for the payment run (`make finance-export`) · the payment-batch screen and the vendor accounts it compares with (`make finance-screen`) |
| `app/domains/finance/rules/statement_files.py` · `app/domains/finance/statement_import.py` · `scripts/tools/finance_statement.py` · `finance_year.py` · `scenarios/statements/` | The MT940, camt.053 and CSV readers · the check that a file foots before it is stored · `make finance-statement` and `make finance-year` · bank files in real layouts (invented content) |
| `app/domains/finance/rules/ledger_files.py` · `app/domains/finance/ledger_import.py` · `scripts/tools/finance_invoices.py` · `scenarios/ledger/` | The ERP's invoice and vendor files read one row per bill, nothing guessed · `make finance-invoices` · files in the shapes real exports take (invented content) |
| `tests/domains/finance/rules/test_reconciliation.py` · `tests/domains/finance/` | The rules, one trap each · the store, use cases and tools |
| `docs/BRIEF.md` · `docs/DEMO.md` · `docs/FINANCE_CLOSE.md` · `docs/FINANCE_DATA.md` · `docs/ORIGIN.md` | The one-page brief · what runs, in what order · what is built and what is not · the data: what comes in, what is kept, what goes out · where this repository comes from |

## 🚧 Known gaps

- **No real data yet.** No customer's bank or ERP file has been read; the readers ran on other people's public sample files. A pilot's first week is `--check` on the client's own files.
- **No live connections.** A person exports the bank statement and the ERP's bills as files, or drops them in a folder; there is no bank API and no QuickBooks connection.
- **The hold stops what the firm prepares.** A client who pays straight from BILL, QuickBooks Bill Pay or a bank portal is not stopped, and a bank change made there is not seen yet.
- **No bank has accepted the bank file.** It is SEPA `pain.001`, or NACHA for US dollars, checked against the format's own arithmetic, not a bank's portal.
- **"A second person" is the signed-in person of the conversation,** not whoever clicks approve, and the evidence record is assembled from the rows: it is not tamper-evident.
- **Model behaviour is barely tested.** Only first decisions, on a local model; the hosted `chat` model has not been run.

## 📚 Further reading

[docs/BRIEF.md](docs/BRIEF.md) · [docs/DEMO.md](docs/DEMO.md) · [docs/FINANCE_CLOSE.md](docs/FINANCE_CLOSE.md) · [docs/FINANCE_DATA.md](docs/FINANCE_DATA.md) (this project) · [docs/ORIGIN.md](docs/ORIGIN.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/GRAPH_PATTERNS.md](docs/GRAPH_PATTERNS.md) (the graph, each pattern with the bug that motivated it) ·
[docs/TOOL_PATTERNS.md](docs/TOOL_PATTERNS.md) · [docs/ACCESS_PATTERNS.md](docs/ACCESS_PATTERNS.md) · [docs/README.md](docs/README.md) (the map of every pattern) · [.specify/memory/constitution.md](.specify/memory/constitution.md) · [deploy/README.md](deploy/README.md) (the runbook)
