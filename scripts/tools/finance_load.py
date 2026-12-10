"""Loads the seeded sample month (`scripts/tools/finance_sample.py`) into one tenant's ledger, so the finance agent has something to read: `make finance-load TENANT=ecorp`.

An operator tool for a development stack, not an ERP integration: it replaces the tenant's whole ledger, so running it again leaves the same rows. Needs Postgres
(`make up`) and `make appdata-migrate` for the `fin_*` tables on an existing volume.
"""
import argparse
import asyncio

from app.bootstrap import wire
from app.domains.finance.usecases import load_ledger
from scripts.tools.finance_sample import VENDORS, run


async def load(tenant: str) -> str:
    sample, cleaned, _ = run()
    lines = [ln for c in cleaned for ln in c.lines]
    rejected = [(row_id, c.source, why) for c in cleaned for row_id, why in c.rejected]
    await load_ledger(tenant, {vendor: names for vendor, (names, _) in VENDORS.items()}, sample.invoices, lines, rejected)
    return f"{tenant}: {len(sample.invoices)} invoices, {len(lines)} bank lines, {len(rejected)} rows excluded"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True, help="the tenant whose ledger is replaced")
    args = parser.parse_args()
    wire()
    print(asyncio.run(load(args.tenant)))


if __name__ == "__main__":
    main()
