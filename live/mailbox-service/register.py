"""Register the test accounts of ``live/.env`` in a running service, through
its REST API, and check that they work.

    MAILBOX_SERVICE_TOKEN=... uv run python live/mailbox-service/register.py
        [--url URL] [--count N] [--show]
    uv run python live/mailbox-service/register.py --own-service [--count N] [--show]

For each of the first ``N`` test accounts (default 2): discovery for its
address, ``POST /v1/accounts`` with IMAP and the SMTP server discovery
finds, then ``verify``, its folders and the newest messages of its inbox.
An account whose address the service has already is not added again, only
checked. Nothing in the mailboxes is written. Credentials are never printed,
the addresses only with ``--show``.

With ``--own-service`` it starts a service of its own on a free port, with
a database of its own, makes its admin as an operator does and uses the
admin's token. The service and its folder are removed afterwards.
"""

from __future__ import annotations

import argparse
import os
import sys

from common.accounts import accounts, named, read_env, register
from common.run import Run
from common.service import throwaway_service

from benethos_mailbox_client import ApiError, SyncMailboxClient

DEFAULT_URL = "http://127.0.0.1:8080"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--url", default=DEFAULT_URL)
    where.add_argument("--own-service", action="store_true")
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument(
        "--show", action="store_true", help="name the accounts with their addresses"
    )
    options = parser.parse_args()
    if options.own_service:
        return with_own_service(options.count, options.show)
    token = os.environ.get("MAILBOX_SERVICE_TOKEN")
    if not token:
        sys.exit(
            "set MAILBOX_SERVICE_TOKEN to a token with accounts.connect, "
            "and accounts.manage and mail.read on every account, "
            "or use --own-service"
        )
    return check_all(options.url, token, options.count, options.show)


def with_own_service(count: int, show: bool) -> int:
    """The checks against a service of its own, removed afterwards."""
    with throwaway_service("mailbox-register-") as own:
        return check_all(own.url, own.admin_user.token, count, show)


def check_all(url: str, token: str, count: int, show: bool) -> int:
    """Each of the first ``count`` test accounts in the service at
    ``url``: added, then checked."""
    env = read_env()
    run = Run()
    with SyncMailboxClient(url, token) as mailbox:
        for number, account in enumerate(accounts(env)[:count], start=1):
            print(f"\n== {named(number, account['email'], show)}")
            account_id, outcome = register(mailbox, env, account)
            if account_id is None:
                run.check("in the service", False, outcome)
                continue
            run.check("in the service", True, outcome)
            run.check("its id", True, account_id)
            check_account(run, mailbox, account_id)
    return run.finish()


def check_account(run: Run, mailbox: SyncMailboxClient, account_id: str) -> None:
    """Verify, the folders, the newest of the inbox, the status: each a
    check, a refusal of the API named with its code."""
    try:
        verified = mailbox.verify_account(account_id)
        run.check(
            "verify logs in over IMAP and SMTP",
            verified.status == "connected",
            verified.status,
        )
        roles = sorted(f.role for f in mailbox.list_folders(account_id) if f.role)
        run.check("folders", "inbox" in roles, ", ".join(roles) or "no roles")
        inbox = mailbox.list_messages(account_id, limit=3)
        run.check("the inbox lists", True, f"{len(inbox.items)} shown")
        status = mailbox.get_account(account_id).status
        run.check("status", status == "connected", status)
    except ApiError as exc:
        run.check("the account answers", False, f"{exc.status} {exc.code}")


if __name__ == "__main__":
    sys.exit(main())
