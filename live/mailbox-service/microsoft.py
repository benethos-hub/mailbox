"""Live check of the microsoft adapter against a Microsoft test account.

    # once: sign in in a browser
    uv run python live/mailbox-service/microsoft.py --connect
    # the check, unattended
    uv run python live/mailbox-service/microsoft.py

    # with a code
    uv run python live/mailbox-service/microsoft.py --project --connect
    # the check
    uv run python live/mailbox-service/microsoft.py --project
    # a draft read twice, for the outbox: sends nothing
    uv run python live/mailbox-service/microsoft.py --project --outbox-draft

Needs, in live/.env: the test account's address in LIVE_MICROSOFT_EMAIL.
Listing the address there confirms it as a test account (CLAUDE.md,
golden rule 1). Without ``--project``, an app of your own
(LIVE_MICROSOFT_CLIENT_ID, LIVE_MICROSOFT_CLIENT_SECRET, optional
LIVE_MICROSOFT_TENANT) with the redirect URI
http://localhost:8080/ui/oauth/microsoft/callback. With ``--project``,
the project's app that comes with the service: ``--connect`` then signs
in over the API with a code, which it prints, entered by a person at
Microsoft's page. See docs/mailbox-service/MICROSOFT.md.

The service runs with a database of its own in data/live-microsoft/, or
data/live-microsoft-project/ with ``--project``, which keeps the
encrypted refresh token between runs. A refresh token belongs to the app
that issued it, so the two never share one. The master key, and the
password and a token of its user `admin`, live beside it, readable by the
owner only. The first run makes that user with `users create-admin`.

``--connect`` starts the service and waits until the test account is
connected through the UI. The check then reads folders and mail, the
inline images of one where the inbox has one, makes a folder and a reply
draft and removes them, and sends one mail with a file from the
Microsoft test account to the first test account, which must arrive
under the Message-ID the send answered. The send names its copy in Sent
Items, whose text and file are as sent. A reply to that copy goes to
the first test account as well, and its own copy names what it answers.
The copy gets a keyword, an Outlook category, which is taken off again,
and its conversation must hold it. ``--large`` reads, then sends one mail
of about 7 MB alone, beyond one Graph request: one file goes in one
request, the other through an upload session, and both sides must hold
them whole. Outlook.com blocked the test account once after several
sends in a day, so it stays a run of its own. ``--marks`` reads, then
puts ``$answered`` and ``$forwarded`` on the newest mail of the inbox and
takes them off, one right after the other, and sends nothing.
``--outbox-draft`` stores a draft, reads it twice and deletes it again,
for the outbox, which sends a queued draft only while it reads the same.
It sends nothing. At the
end every mail of this check left in either account, of this run or an
earlier one, is deleted for good, found by the subject. The change feed
must name the copy in Sent Items, which the service learns of through
Graph delta queries only.
For that the worker polls every 20 seconds while the check runs, without
IMAP IDLE. Credentials and mail content are never printed, but for the
start of a report of non-delivery, its addresses masked. The address of
the test account is printed only with ``--show``.
"""

from __future__ import annotations

import argparse
import hashlib
import secrets
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from common.accounts import accounts, read_env, register
from common.mail import remove_folders, sweep
from common.processes import start_service, stop
from common.run import Run
from common.service import Service
from service_common import capabilities
from service_common.microsoft_mail import bounces, inline, large, marks, send_and_check
from service_common.own_service import (
    SYNC_INTERVAL,
    URL,
    WAIT,
    OwnService,
    account_of,
    wait_connected,
)

from benethos_mailbox_client import SyncMailboxClient

# Every mail the check sends starts with it, so a later run finds leftovers.
SUBJECT = "mailbox-service microsoft live check"
FOLDER = "mailbox-service live check"
STEPS = """Then: Accounts. Where the test account is listed, open it and press Sign
in again. Else Connect an account, Sign in with Microsoft, as the test
account."""


def microsoft_env(
    own: OwnService, env: dict[str, str], project: bool
) -> dict[str, str]:
    """The service of ``own``, with the app registration of live/.env, or
    with the project's app."""
    oauth = {
        "MAILBOX_SERVICE_OAUTH_MICROSOFT_TENANT": env.get("LIVE_MICROSOFT_TENANT")
        or "common",
    }
    if not project:
        oauth["MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID"] = env[
            "LIVE_MICROSOFT_CLIENT_ID"
        ]
        oauth["MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_SECRET"] = env.get(
            "LIVE_MICROSOFT_CLIENT_SECRET", ""
        )
    return own.env("MAILBOX_SERVICE_OAUTH_MICROSOFT_", oauth)


def connect_with_code(client: httpx.Client, email: str, show: bool) -> int:
    """Over the API: a code a person enters at Microsoft, then polling
    until the test account is connected. One the service has already signs
    in again, so no run adds another account of the same address."""
    known = account_of(client, "microsoft", email)
    again = {"account_id": known["id"]} if known is not None else {}
    started = client.post("/v1/oauth/microsoft/device", json=again)
    if started.status_code != 200:
        print(f"no code: {started.status_code} {started.text}")
        return 1
    body = started.json()
    print(f"Open {body['verification_uri']} and enter the code {body['user_code']}.")
    whose = f" {email}" if show else ", the address of LIVE_MICROSOFT_EMAIL"
    print(f"Sign in there as the test account{whose}. Waiting...")
    poll = f"/v1/oauth/microsoft/device/{body['sign_in_id']}"
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline:
        time.sleep(body["interval"])
        answer = client.post(poll)
        if answer.status_code != 200:
            print(f"the sign-in ended: {answer.json()['error']['message']}")
            return 1
        account = answer.json()["account"]
        if account is not None:
            if account["email"] != email:
                print("signed in with another account than the test account")
                return 1
            print("connected; run the check without --connect now")
            return 0
    print("not connected in time")
    return 1


def check(
    run: Run,
    client: httpx.Client,
    mailbox: SyncMailboxClient,
    ms_id: str,
    bot: dict[str, str],
    bot_id: str,
    large_only: bool = False,
    marks_only: bool = False,
) -> None:
    """What the API answers is checked with ``client``. ``mailbox``, the
    Python client, finds and deletes the test mail. ``large_only`` reads,
    then sends the large mail alone. ``marks_only`` reads, then marks the
    newest mail of the inbox and takes the marks off, and sends nothing."""
    base = f"/v1/accounts/{ms_id}"
    print("\n== reading")
    verified = client.post(f"{base}/verify")
    if not run.check(
        "the token works",
        verified.status_code == 200,
        f"{verified.status_code} {verified.json().get('error', {}).get('code', '')}: "
        f"{verified.json().get('error', {}).get('message', '')}",
    ):
        print("connect the account again with --connect, then run this again")
        return
    capabilities.named(run, verified.json(), capabilities.MICROSOFT)
    items = _reading(run, client, base)
    inline(run, client, base)
    # One that came back late, after an earlier run had ended.
    bounces(mailbox, ms_id, SUBJECT)
    if large_only:
        _large_only(run, client, mailbox, ms_id, bot, bot_id)
        return
    if marks_only:
        marks(run, client, base)
        return

    print("\n== folders")
    remove_folders(mailbox, ms_id, (FOLDER, f"{FOLDER} 2"))
    made = client.post(f"{base}/folders", json={"name": FOLDER})
    if run.check("create a folder", made.status_code == 201):
        folder_id = made.json()["id"]
        renamed = client.patch(
            f"{base}/folders/{folder_id}", json={"name": f"{FOLDER} 2"}
        )
        run.check("rename it, same id", renamed.json().get("id") == folder_id)
        gone = client.delete(f"{base}/folders/{folder_id}")
        run.check("delete it", gone.status_code == 204)

    print("\n== drafts")
    if items:
        draft = client.post(
            f"{base}/drafts",
            json={
                "reference": {"message_id": items[0]["id"], "action": "reply"},
                "text": "A reply draft of the live check.",
            },
        )
        if run.check("a reply draft", draft.status_code == 201, str(draft.status_code)):
            _reply_draft(run, client, base, draft.json()["id"])

    _sending(run, client, mailbox, ms_id, bot, bot_id)


def _reply_draft(run: Run, client: httpx.Client, base: str, draft_id: str) -> None:
    """The reply draft read, replaced and deleted for good, by its id
    alone: a draft of the account's owner may have the same subject."""
    current = draft_id
    try:
        stored = client.get(f"{base}/messages/{draft_id}").json()
        run.check(
            "it knows what it answers",
            stored.get("reference") is not None and bool(stored.get("in_reply_to")),
        )
        replaced = client.put(
            f"{base}/drafts/{draft_id}",
            json={
                "reference": {**stored["reference"], "quote": False},
                "to": [{"email": a["email"]} for a in stored.get("to", [])],
                "subject": stored.get("subject") or "",
                "text": (stored.get("text_body") or "") + "\nChanged.",
            },
        )
        run.check("replace it as a whole", replaced.status_code == 200)
        if replaced.status_code == 200:
            # Outlook stores a new message: from now on the draft has its id.
            current = replaced.json()["id"]
    finally:
        deleted = client.delete(f"{base}/drafts/{current}")
        run.check("delete it", deleted.status_code == 204)


def _reading(run: Run, client: httpx.Client, base: str) -> list[dict[str, Any]]:
    """Folders, the inbox, a message and its source, a search, All Mail.
    The first mails of the inbox."""
    folders = client.get(f"{base}/folders").json()
    roles = {f.get("role") for f in folders}
    run.check("folders with their roles", {"inbox", "sent", "drafts", "trash"} <= roles)
    inbox = client.get(f"{base}/messages", params={"folder": "inbox", "limit": 5})
    run.check("the inbox lists", inbox.status_code == 200)
    items = inbox.json().get("items", [])
    if items:
        one = client.get(f"{base}/messages/{items[0]['id']}")
        run.check("a message opens", one.status_code == 200)
        raw = client.get(f"{base}/messages/{items[0]['id']}/raw")
        run.check("its source", raw.status_code == 200 and b":" in raw.content[:200])
    searched = client.get(f"{base}/messages", params={"q": "zz-no-such-mail-zz"})
    run.check("a search", searched.status_code == 200)
    everywhere = client.get(f"{base}/messages", params={"folder": "all", "limit": 20})
    outside = {f["id"] for f in folders if f.get("role") in ("trash", "junk")}
    listed = everywhere.json().get("items", []) if everywhere.status_code == 200 else []
    run.check(
        "All Mail leaves out the trash and junk",
        everywhere.status_code == 200
        and not any(outside & set(m["folder_ids"]) for m in listed),
        f"{everywhere.status_code}, {len(listed)} listed",
    )
    return list(items)


def _sending(
    run: Run,
    client: httpx.Client,
    mailbox: SyncMailboxClient,
    ms_id: str,
    bot: dict[str, str],
    bot_id: str,
) -> None:
    """A mail and a reply to the first test account, and whatever is left
    of them deleted for good."""
    base = f"/v1/accounts/{ms_id}"
    print("\n== sending, to the first test account only")
    since = client.get(f"{base}/changes").json()["state"]
    subject = f"{SUBJECT} {secrets.token_hex(4)}"
    try:
        sending = (ms_id, since, subject)
        send_and_check(run, client, mailbox, sending, bot, bot_id, 4 * SYNC_INTERVAL)
    finally:
        sweep(mailbox, [(bot_id, "inbox"), (ms_id, "sent"), (ms_id, "trash")], SUBJECT)


def _large_only(
    run: Run,
    client: httpx.Client,
    mailbox: SyncMailboxClient,
    ms_id: str,
    bot: dict[str, str],
    bot_id: str,
) -> None:
    """The large mail alone, one send: Outlook.com blocked the test account
    once after several sends in a day."""
    base = f"/v1/accounts/{ms_id}"
    print("\n== a large mail, to the first test account only")
    subject = f"{SUBJECT} {secrets.token_hex(4)} large"
    try:
        large(run, client, mailbox, base, bot, bot_id, subject)
    finally:
        sweep(mailbox, [(bot_id, "inbox"), (ms_id, "sent"), (ms_id, "trash")], SUBJECT)


def outbox_draft(run: Run, client: httpx.Client, account_id: str, email: str) -> None:
    """A draft read twice: the outbox keeps a digest of a queued draft and
    sends only while the draft reads the same. Graph renders a draft
    anew for each read. Sends nothing, the draft is deleted at the end."""
    base = f"/v1/accounts/{account_id}"
    made = client.post(
        f"{base}/drafts",
        json={
            "to": [{"email": email}],
            "subject": f"{SUBJECT} outbox draft {secrets.token_hex(4)}",
            "text": "A draft of live/mailbox-service/microsoft.py. It is not sent.",
        },
    )
    if not run.check(
        "a draft is stored", made.status_code == 201, str(made.status_code)
    ):
        return
    draft_id = made.json()["id"]
    try:
        reads = [client.get(f"{base}/messages/{draft_id}/raw") for _ in range(2)]
        digests = {hashlib.sha256(r.content).hexdigest() for r in reads}
        run.check(
            "the draft reads the same twice, so the outbox can tell a change",
            all(r.status_code == 200 for r in reads) and len(digests) == 1,
            f"{[r.status_code for r in reads]}, {len(digests)} digest(s)",
        )
    finally:
        gone = client.delete(f"{base}/drafts/{draft_id}")
        run.check("the draft is deleted again", gone.status_code == 204)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--connect", action="store_true", help="connect the test account"
    )
    parser.add_argument("--project", action="store_true", help="with the project's app")
    parser.add_argument(
        "--large", action="store_true", help="read, then send the large mail alone"
    )
    parser.add_argument(
        "--outbox-draft",
        action="store_true",
        help="whether a draft reads the same twice, for the outbox; sends nothing",
    )
    parser.add_argument(
        "--marks",
        action="store_true",
        help="read, then mark and unmark the newest inbox mail; sends nothing",
    )
    parser.add_argument(
        "--show", action="store_true", help="name the test account with its address"
    )
    options = parser.parse_args()
    env = read_env()
    email = (env.get("LIVE_MICROSOFT_EMAIL") or "").strip().lower()
    if not email or not (options.project or env.get("LIVE_MICROSOFT_CLIENT_ID")):
        print(
            "not set up: LIVE_MICROSOFT_EMAIL in live/.env, and "
            "LIVE_MICROSOFT_CLIENT_ID without --project"
        )
        return 2
    own = OwnService(
        Path(
            "data/live-microsoft-project" if options.project else "data/live-microsoft"
        )
    )
    service = microsoft_env(own, env, options.project)
    # The keys are made on the first run; the database keeps them after.
    process = start_service(service, URL, init_keys=own.fresh)
    run = Run()
    try:
        running = Service(URL, own.admin(service))
        with running.admin(timeout=120) as client, running.mailbox() as mailbox:
            if options.connect:
                if options.project:
                    return connect_with_code(client, email, options.show)
                return wait_connected(own, client, "microsoft", email, STEPS)
            account = account_of(client, "microsoft", email)
            if not run.check("the test account is connected", account is not None):
                print("run with --connect first")
                return 1
            assert account is not None
            if options.outbox_draft:
                outbox_draft(run, client, account["id"], email)
                return run.finish()
            bot = accounts(env)[0]
            bot_id, outcome = register(mailbox, env, bot)
            if not run.check(
                "the first test account in the service", bot_id is not None, outcome
            ):
                return 1
            assert bot_id is not None
            check(
                run,
                client,
                mailbox,
                account["id"],
                bot,
                bot_id,
                options.large,
                options.marks,
            )
    finally:
        stop(process)
    return run.finish()


if __name__ == "__main__":
    sys.exit(main())
