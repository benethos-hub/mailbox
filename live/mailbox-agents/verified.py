"""The live check of a group of categorization that asks for a passed
sender check, against the test account of containers/live/mailbox-agents/.
It WRITES to that account and puts the mail back.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/verified.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

The invented mail holds one invoice of CloudHost whose sender check
passes and two more of CloudHost that stay unknown. The check adds two
forged ones: sent over SMTP by books@agents.test, which gets a fresh
password for it, with the From of CloudHost and an entry of
Authentication-Results each, one of the server of the account that says
``dmarc=fail``, one of another server that says ``dmarc=pass``.
Stalwart keeps such entries for mail of a user signed in (measured
2026-11-18). Then it runs ``categorization`` in ``full`` with a list of
one group, CloudHost, once with ``"sender_check": "required"`` and once
without, each time with a state file of its own. With it the keyword is
set on the invoice that passed alone, without it on every mail of
CloudHost. No model is asked: the group has no topic. At the end the
keywords come off and the two forged mails are deleted. Each check says
ok or FAILED, and the exit code is 1 if one failed. Never point it at an
account that is not a test account.
"""

from __future__ import annotations

import asyncio
import json
import smtplib
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from agents_common import (  # beside this script
    DAYS,
    Snapshot,
    connect_mailbox,
    inbox_snapshot,
    mail,
    parse_settings,
    put_back,
    run_checks,
    snapshot,
    worker,
)
from agents_common.administration import admin_token
from agents_common.stalwart import SMTPS_PORT, fresh_password, test_ca_context

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime import grants
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import ActionRow, Store
from benethos_mailbox_client import SyncMailboxClient

ME = "agents@agents.test"
BOOKS = "books@agents.test"
DOMAIN = "cloudhost.example"
KEYWORD = "agent-partner-cloudhost"
TOKEN_NAME = "live verified"
# The two forged mails by the name in their Message-ID, with the entry
# each carries and what the service must make of it.
FORGED = {
    "forged-fail": (
        f"mail.agents.test; dmarc=fail header.from={DOMAIN}",
        "fail",
    ),
    "forged-foreign": (
        f"mx.elsewhere.example; dmarc=pass header.from={DOMAIN}",
        "unknown",
    ),
}
# The invoice of mail.py whose sender check passes.
PASSED = "inv-cloudhost-1"
# How long the forged mails may take to arrive.
ARRIVAL = 60


def _list(required: bool) -> dict[str, object]:
    group: dict[str, object] = {
        "name": "CloudHost",
        "keyword": KEYWORD,
        "senders": [f"*@{DOMAIN}"],
    }
    if required:
        group["sender_check"] = "required"
    return {"groups": [group]}


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    folder: Path
    stack: ExitStack
    before: Snapshot = field(default_factory=dict)
    # Every mail of CloudHost in the inbox: its name and its sender check.
    cloudhost: dict[MessageRef, tuple[str, str]] = field(default_factory=dict)
    forged: list[MessageRef] = field(default_factory=list)
    admin: SyncMailboxClient | None = None
    admin_token: tuple[str, str] | None = None
    put_back_done: bool = False

    @property
    def account(self) -> str:
        return self.settings.accounts[0]

    def agent(self, required: bool, stage: str = "full") -> Categorization:
        name = "required" if required else "without"
        listed = self.folder / f"{name}.json"
        listed.write_text(json.dumps(_list(required)), encoding="utf-8")
        found = self.settings.model_copy(
            update={
                "stage": stage,
                "categorization_file": listed,
                "data_dir": self.folder / name,
            }
        )
        agent = Categorization(found)
        agent.prepare()
        return agent

    async def sort(self, required: bool) -> list[ActionRow]:
        agent = self.agent(required)
        folder = agent.settings.data_dir
        folder.mkdir()
        with Store.open(folder / "categorization.db") as store:
            categorization = worker(agent, store, self.mailbox, None)
            await categorization.backfill(DAYS)
            await categorization.drain()
            return store.actions()

    async def carrying(self) -> dict[str, bool]:
        """Whether each mail of CloudHost carries the keyword, by name."""
        after = await snapshot(self.mailbox, list(self.cloudhost))
        return {
            name: KEYWORD in {k.casefold() for k in after[ref][1]}
            for ref, (name, _) in self.cloudhost.items()
        }


def _forged(name: str, entry: str) -> EmailMessage:
    found = EmailMessage()
    found["From"] = f"CloudHost Billing <billing@{DOMAIN}>"
    found["To"] = ME
    found["Subject"] = "Ihre Rechnung R-2026-1299"
    found["Date"] = format_datetime(mail.NOW)
    found["Message-ID"] = f"<{name}@invented.example>"
    found["Authentication-Results"] = entry
    found.set_content(
        "Guten Tag,\n\nanbei Ihre Rechnung über 99,00 EUR.\n\nIhr CloudHost-Team"
    )
    return found


async def setup(live: Live) -> str:
    url = live.settings.service_url or ""
    live.admin = live.stack.enter_context(
        SyncMailboxClient(
            base_url=url, token=admin_token(url, TOKEN_NAME), allow_http=True
        )
    )
    me = live.admin.get_me()
    mine = [t for t in live.admin.list_tokens(me.user_id) if t.name == TOKEN_NAME]
    live.admin_token = (me.user_id, mine[-1].id)
    live.before = await inbox_snapshot(live.mailbox, live.settings)
    return f"{len(live.before)} messages in the inbox, a token of the administrator"


async def forge(live: Live) -> str:
    password = fresh_password("books")
    with smtplib.SMTP_SSL(
        "127.0.0.1", SMTPS_PORT, context=test_ca_context(), timeout=30
    ) as smtp:
        smtp.login(BOOKS, password)
        for name, (entry, _) in FORGED.items():
            smtp.send_message(_forged(name, entry), from_addr=BOOKS, to_addrs=[ME])
    end = time.monotonic() + ARRIVAL
    while time.monotonic() < end:
        await _read_cloudhost(live)
        arrived = {name for name, _ in live.cloudhost.values()}
        if set(FORGED) <= arrived:
            live.forged = [r for r, (n, _) in live.cloudhost.items() if n in FORGED]
            return f"both in the inbox, sent by {BOOKS} as CloudHost"
        await asyncio.sleep(3)
    raise AssertionError(f"the forged mails did not arrive in {ARRIVAL} seconds")


async def _read_cloudhost(live: Live) -> None:
    since = date.today() - timedelta(days=DAYS)
    found = await live.mailbox.recent(since, live.settings.accounts, roles=("inbox",))
    for ref in found:
        if ref in live.cloudhost:
            continue
        message = await live.mailbox.message(ref)
        sender = message.sender.email if message.sender else ""
        if sender.casefold().endswith(f"@{DOMAIN}"):
            name = mail.local(message.message_id_header)
            live.cloudhost[ref] = (name, message.sender_check)


async def checks_said(live: Live) -> str:
    said = {name: check for name, check in live.cloudhost.values()}
    wanted = {PASSED: "pass", **{n: c for n, (_, c) in FORGED.items()}}
    wrong = {n: said.get(n) for n, c in wanted.items() if said.get(n) != c}
    if wrong:
        raise AssertionError(f"the service says {wrong}, expected {wanted}")
    passed = sum(check == "pass" for check in said.values())
    return (
        f"{len(said)} mails of CloudHost: {passed} pass, the one of a failed "
        "entry fail, the one under another server's name unknown"
    )


async def required(live: Live) -> str:
    actions = await live.sort(True)
    carrying = await live.carrying()
    marked = sorted(name for name, has in carrying.items() if has)
    if marked != [PASSED]:
        raise AssertionError(f"the keyword on {marked}, on {PASSED} alone expected")
    ours = [a for a in actions if a.ref in live.cloudhost]
    done = sum(a.executed for a in ours)
    if len(ours) != len(live.cloudhost) or done != 1:
        raise AssertionError(f"{len(ours)} actions, {done} carried out")
    return (
        f"the keyword set on the invoice that passed, {len(ours) - done} "
        "recorded only, the forged among them"
    )


async def without(live: Live) -> str:
    actions = await live.sort(False)
    carrying = await live.carrying()
    if not all(carrying.values()):
        missing = sorted(name for name, has in carrying.items() if not has)
        raise AssertionError(f"no keyword on {missing}")
    done = sum(a.executed for a in actions if a.ref in live.cloudhost)
    return f"the keyword on all {len(carrying)}, the forged as well, {done} set now"


async def status(live: Live) -> str:
    said = await grants.lines(live.agent(True, "shadow"), live.mailbox)
    if said:
        raise AssertionError(f"status says {said}")
    return "no line: the account checks senders, its authserv_id is set"


async def clean(live: Live) -> str:
    moved = await put_back(live.mailbox, live.before, KEYWORD)
    deleted = 0
    if live.admin is not None:
        for ref in live.forged:
            live.admin.delete_message(live.account, ref.message_id, permanent=True)
            deleted += 1
        live.forged.clear()
        if live.admin_token is not None:
            live.admin.revoke_token(*live.admin_token)
            live.admin_token = None
    live.put_back_done = True
    after = await snapshot(live.mailbox, live.before)
    if after != live.before:
        raise AssertionError("the inbox is not as it was")
    return f"{moved} moved back, the keyword off, {deleted} forged deleted, token gone"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("the inbox before", setup),
    ("two forged mails", forge),
    ("what the service says", checks_said),
    ("sender_check required, in full", required),
    ("without the field, in full", without),
    ("status", status),
    ("put back", clean),
]


async def run(settings: Settings) -> int:
    async with connect_mailbox(settings) as mailbox:
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            live = Live(settings, mailbox, Path(folder), stack)
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                if not live.put_back_done and (live.before or live.forged):
                    print(f"         {await clean(live)}")
    return 1 if failed else 0


if __name__ == "__main__":
    found = parse_settings("verified", "The live check of a verified sender.")
    sys.exit(asyncio.run(run(found)))
