"""Signs a month off, reopens it, or lists the months' states: `make finance-period ARGS="--tenant ecorp --period 2026-11 --state reconciled --by maya"`.

An operator tool, and deliberately not a tool of the agent: a month's sign-off is a person's act, so the model has no way to take it. A month goes open, reconciled, locked, one step at a time
(`reconciled` can go back to `open`; `locked` is final), and every step is kept with who took it (`fin_period_events`). While a month is not open, no new bank line can be added to it and no
match can be posted to one of its lines. Needs Postgres (`make up`) and `make appdata-migrate` for the tables on an existing volume.
"""
import argparse
import asyncio

from app.bootstrap import wire
from app.core.statements import PeriodState
from app.domains.finance.ports import ledger_store
from app.domains.finance.usecases import set_period_state


async def run(tenant: str, period: str | None, state: str | None, by: str | None) -> str:
    if period is None:
        states = await ledger_store.get().period_states(tenant)
        return "\n".join(f"{month}: {value}" for month, value in sorted(states.items())) or f"{tenant}: every month is open"
    if state is None or by is None:
        raise SystemExit("--state and --by are needed to change a month")
    await set_period_state(tenant, period, PeriodState(state), by)
    return f"{tenant} {period}: {state} (by {by.strip()})"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--period", help="the month, YYYY-MM; leave out to list the months that are signed off")
    parser.add_argument("--state", choices=[s.value for s in PeriodState])
    parser.add_argument("--by", help="who is signing off: kept with the change")
    args = parser.parse_args()
    wire()
    print(asyncio.run(run(args.tenant, args.period, args.state, args.by)))


if __name__ == "__main__":
    main()
