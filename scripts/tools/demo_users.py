"""Every demo sign-in in one table (`make demo-users`).

The people live in Casdoor's init file, in two writers' hands: `front-door-bootstrap` makes `ethan` and `oncall`, `mail-demo-setup` the approvers (`lead`, `reader`,
`outsider`, the service account). A person who wanted to sign in had to run both and read two outputs. This reads the one file and lists everyone with the role each holds.
The file is the user's own (mode 0600, under their home); the service account's password stays out of the table, as it does in the demo's own output: the watcher is
handed it, nobody signs in as it. The finance jobs container is the exception that needs the login in `.env` (it starts the bank check after a statement and the mail runs), so the
output ends with the two lines to add and a command that reads the password from the file; the tool still never prints it.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any

SERVICE_ROLE = "system-runner"  # a Casdoor user in this role starts runs and never signs in (constitution 5.0.0)
SIGN_IN_URL = "https://api.localhost:8443"


def roles_by_user(document: dict[str, Any]) -> dict[str, list[str]]:
    held: dict[str, list[str]] = {}
    for role in document.get("roles") or []:
        for user in role.get("users") or []:
            held.setdefault(user, []).append(role["name"])
    return held


def rows(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """(organization, user, roles, password) for each person, the built-in administrator left out; the service account's password is blank."""
    held = roles_by_user(document)
    people = []
    for user in document.get("users") or []:
        if user.get("owner") == "built-in":
            continue
        key = f"{user['owner']}/{user['name']}"
        roles = sorted(held.get(key, []))
        password = "" if SERVICE_ROLE in roles else str(user.get("password") or "")
        people.append((user["owner"], user["name"], ", ".join(roles) or "-", password))
    return sorted(people, key=lambda row: (row[0] != "ecorp", row[0], not row[3], row[1]))


def render(people: list[tuple[str, str, str, str]]) -> str:
    header = ("organization", "user", "role", "password")
    table = [header, *[(o, u, r, p or "(service account: never signs in)") for o, u, r, p in people]]
    widths = [max(len(row[i]) for row in table) for i in range(3)]
    lines = ["  ".join(cell.ljust(width) for cell, width in zip(row[:3], widths, strict=True)) + "  " + row[3] for row in table]
    return "\n".join(lines)


def jobs_login(people: list[tuple[str, str, str, str]], file: Path) -> str:
    """The `.env` lines the finance jobs container needs to sign in as the first service account (ecorp's, the finance demo's tenant), or "" when there is none. The password is read by the
    command, never printed here. Without these the container read a dropped statement, told the team "a bank check was started", and could not start it (found walking docs/DEMO.md)."""
    accounts = [(org, user) for org, user, _roles, password in people if not password]
    if not accounts:
        return ""
    org, user = accounts[0]
    read = f"python -c \"import json;print(next(u['password'] for u in json.load(open('{file}'))['users'] if u['owner']=='{org}' and u['name']=='{user}'))\""
    return (
        "\nThe finance jobs container signs in as the service account to start the bank check after a statement and the mail runs; without it a statement is read and told but no check starts.\n"
        f"Add to .env, then `make up-all`:\n  MAIL_WATCH_USERNAME={user}\n  MAIL_WATCH_PASSWORD=<its initial password, which is not printed here; to read it from your own file: {read}>"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List every demo user of the front door: organization, user, role, initial password.")
    parser.add_argument("--init-data-dir", required=True, help="the directory of Casdoor's init_data.json (make passes FRONT_DOOR_INIT_DIR)")
    args = parser.parse_args(argv)
    file = Path(args.init_data_dir) / "init_data.json"
    if not file.is_file():
        print(f"No {file}: run `make up-all` first (it writes the file before Casdoor starts).", file=sys.stderr)
        return 1
    people = rows(json.loads(file.read_text(encoding="utf-8")))
    print(f"Sign in at {SIGN_IN_URL}: type the organization, then the user and password Casdoor asks for.\n")
    print(render(people))
    print("\nThese are INITIAL passwords: a person who changed theirs keeps the new one. A person with an `*-approver` role answers the team's runs; one with no role works in their own chats.")
    if login := jobs_login(people, file):
        print(login)
    return 0


if __name__ == "__main__":
    sys.exit(main())
