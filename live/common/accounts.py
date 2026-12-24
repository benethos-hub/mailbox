"""The test accounts of ``live/.env``, and adding them to a service."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from benethos_mailbox_client import ApiError, SyncMailboxClient

from .envfile import read_env_file
from .run import Run

ENV_FILE = Path(__file__).parents[1] / ".env"


def read_env(path: Path = ENV_FILE) -> dict[str, str]:
    if not path.exists():
        sys.exit(f"{path} is missing; copy live/.env.example and fill it in")
    return {k: v for k, v in read_env_file(path).items() if v}


def accounts(env: dict[str, str]) -> list[dict[str, str]]:
    """The test accounts, in the order of ``live/.env``. Only these are
    confirmed test accounts (CLAUDE.md, golden rule 1)."""
    found = []
    number = 1
    while f"LIVE_ACCOUNT_{number}_EMAIL" in env:
        prefix = f"LIVE_ACCOUNT_{number}_"
        found.append(
            {
                "email": env[prefix + "EMAIL"],
                "password": env.get(prefix + "PASSWORD", ""),
                "username": env.get(prefix + "USERNAME", env[prefix + "EMAIL"]),
            }
        )
        number += 1
    if not found:
        sys.exit("no LIVE_ACCOUNT_1_EMAIL in live/.env")
    return found


def named(number: int, address: str, show: bool) -> str:
    """How a check calls the test account ``number``: by its number, with
    its address only where the person asked for it with ``--show``. The
    output of a run is pasted into issues and chats."""
    return f"account {number} ({address})" if show else f"account {number}"


def imap_settings(
    env: dict[str, str], account: dict[str, str], discovered: dict[str, Any]
) -> dict[str, Any]:
    """The IMAP settings of a test account: ``LIVE_IMAP_*`` where set, else
    what discovery found. For sending ``LIVE_SMTP_*``, each on its own."""
    smtp = {k: v for k, v in discovered.items() if k.startswith("smtp_")}
    if "LIVE_IMAP_HOST" not in env:
        settings = dict(discovered)
    else:
        settings = {"host": env["LIVE_IMAP_HOST"], **smtp}
        if "LIVE_IMAP_PORT" in env:
            settings["port"] = int(env["LIVE_IMAP_PORT"])
        if "LIVE_IMAP_SECURITY" in env:
            settings["security"] = env["LIVE_IMAP_SECURITY"]
    if "LIVE_SMTP_HOST" in env:
        settings["smtp_host"] = env["LIVE_SMTP_HOST"]
    if "LIVE_SMTP_PORT" in env:
        settings["smtp_port"] = int(env["LIVE_SMTP_PORT"])
    if "LIVE_SMTP_SECURITY" in env:
        settings["smtp_security"] = env["LIVE_SMTP_SECURITY"]
    settings["username"] = account["username"]
    return settings


def register(
    mailbox: SyncMailboxClient, env: dict[str, str], account: dict[str, str]
) -> tuple[str | None, str]:
    """The test account in the service, added through the API with IMAP and
    the SMTP server discovery finds: its id, and what happened. An account
    whose address the service has already is not added again."""
    known = mailbox.list_accounts(address=account["email"])
    for existing in known.items:
        if existing.email.lower() == account["email"].lower():
            return existing.id, "already there"
    found = mailbox.discover_account(account["email"])
    discovered: dict[str, Any] = next(
        (c.settings for c in found.candidates if c.settings), {}
    )
    try:
        created = mailbox.create_account(
            "imap",
            account["email"],
            settings=imap_settings(env, account, discovered),
            credentials={"password": account["password"]},
        )
    except ApiError as exc:
        return None, f"{exc.status} {exc.message}"
    return created.id, "added"


def register_all(
    run: Run,
    mailbox: SyncMailboxClient,
    env: dict[str, str],
    wanted: list[dict[str, str]],
) -> list[str]:
    """The ids of ``wanted`` in the service, one check each. Fewer ids than
    accounts means one did not connect."""
    ids: list[str] = []
    for account in wanted:
        account_id, outcome = register(mailbox, env, account)
        if run.check(
            f"account {len(ids) + 1} in the service", account_id is not None, outcome
        ):
            ids.append(str(account_id))
    return ids
