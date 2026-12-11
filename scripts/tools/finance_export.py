"""What the payment run and the ERP read from the close assistant: `make finance-export ARGS="holds --tenant ecorp"`, `journal`, and `done`.

`holds` writes the open holds as CSV (the invoices the payment run must skip). `journal` writes the recorded matches as CSV for an ERP to import as one journal (the `action_id` column is the key
the ERP uses to skip a row it has seen); a match the rules no longer support is left out and listed on stderr with why, never exported. Neither changes anything: the assistant records, a person
carries out. `done` is that person telling the app the ERP took the matches: `done --tenant ecorp --ids 3,4 --ref QBO-BATCH-7 --by maya` marks exactly those open matches `done`, with the ERP's reference
and who said so. Needs Postgres (`make up`) and `make appdata-migrate` on an existing volume.
"""
import argparse
import asyncio
import sys

from app.bootstrap import wire
from app.domains.finance.usecases import complete_matches, holds_export, journal_export


async def run(command: str, tenant: str, ids: list[int] | None = None, ref: str | None = None, by: str | None = None) -> tuple[str, str]:
    """`(stdout, stderr)`: the file or the confirmation, and what was left out or left alone."""
    if command == "holds":
        return await holds_export(tenant), ""
    if command == "journal":
        text, withheld = await journal_export(tenant)
        return text, "".join(f"left out action #{action_id}: {why}\n" for action_id, why in withheld)
    if not ids or ref is None or by is None:
        raise SystemExit("--ids, --ref and --by are needed to mark matches done")
    changed = await complete_matches(tenant, ids, by, ref)
    left = [i for i in ids if i not in changed]
    return f"{tenant}: {len(changed)} match(es) done ({', '.join(map(str, changed)) or 'none'}) under {ref.strip()}, by {by.strip()}\n", (
        f"left alone (not an open match of this tenant): {', '.join(map(str, left))}\n" if left else ""
    )


def _ids(text: str) -> list[int]:
    try:
        return [int(part) for part in text.split(",") if part.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError("--ids is a comma-separated list of action numbers") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["holds", "journal", "done"])
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--ids", type=_ids, help="done: the action numbers the ERP took, from the journal's action_id column")
    parser.add_argument("--ref", help="done: the ERP's own reference for the batch")
    parser.add_argument("--by", help="done: who is saying so; kept with the change")
    args = parser.parse_args()
    wire()
    out, err = asyncio.run(run(args.command, args.tenant, args.ids, args.ref, args.by))
    sys.stdout.write(out)
    sys.stderr.write(err)


if __name__ == "__main__":
    main()
