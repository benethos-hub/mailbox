"""The live check of a forward that ``forwarding`` sends, against the
test account of containers/live/mailbox-agents/. It SENDS mail, but only
inside the Stalwart of that setup, from the test account to the second
account ``books@agents.test`` that setup.sh makes, and deletes it again.
Its password is set anew for the run, as the administrator of Stalwart,
and kept nowhere.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/forwarding_send.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

It signs in to the UI of the service as the administrator of the live
setup, makes a token of one day, and with it users of its own on the
test account: one whose grant to send is narrowed to books@agents.test
and five a day, one whose grant sends to anyone, one whose grant names
another address. The user agents sets ``agent-invoice`` on the invoice of
CloudHost, whose sender check passes, and on the one of Telco, whose
check is unknown. Then forwarding with a rule that sends, in turn: under
the grant to anyone and under the one to another address it ends before
it drafts anything. In ``suggest`` one draft, nothing sent, no keyword.
In ``full`` on the state of ``suggest`` nothing sent: that draft is the
owner's. In ``full`` on a state of its own one forward sent through the
outbox, its job followed until ``sent``: one mail in the inbox of books,
its copy in the sent folder, its draft gone, the draft of ``suggest``
still there, the original marked ``agent-forwarded`` and ``$forwarded``.
The invoice of Telco is neither drafted nor sent. A second run and a
state file made anew send nothing. Last it measures which right reading
a job needs, and puts everything back: the mail of books, the copy, the
drafts, the keywords, the users and the token. Each check says ok or
FAILED, and the exit code is 1 if one failed. Never point it at an
account that is not a test account.
"""

from __future__ import annotations

import asyncio
import email
import imaplib
import json
import secrets
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from agents_common import (  # beside this script
    DAYS,
    connect_mailbox,
    parse_settings,
    run_checks,
    worker,
)
from agents_common.administration import AdminToken, admin_client
from agents_common.stalwart import IMAPS_PORT, fresh_password, test_ca_context
from pydantic import SecretStr

from benethos_mailbox_agents.agents.forwarding.agent import Forwarding
from benethos_mailbox_agents.errors import SendGrantError
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime import sends
from benethos_mailbox_agents.runtime.metrics import Metrics
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import Store
from benethos_mailbox_client import ApiError, Grant, SyncMailboxClient

# The invoice whose sender check passes, and the one whose check is unknown.
PASSED, UNKNOWN = "inv-cloudhost-1", "inv-telco-1"
KEYWORD = "agent-invoice"
# The second account of the setup, and Stalwart's administration, which
# sets its password anew for each run: it is kept nowhere.
BOOKS = "books@agents.test"
# The subject the service gives the forward of the invoice that passes.
SUBJECT = "Fwd: Ihre Rechnung R-2026-1101"
# The rights beside sending: reading, drafts, the keyword on the original.
READING = ("mail.read", "drafts", "update_message")
TOKEN_NAME = "live forwarding send"
# How long the outbox may take to send.
SEND_SECONDS = 90


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    folder: Path
    stack: ExitStack
    admin: SyncMailboxClient | None = None
    admin_token: AdminToken | None = None
    users: dict[str, tuple[str, str]] = field(default_factory=dict)
    refs: dict[str, MessageRef] = field(default_factory=dict)
    stores: dict[str, Store] = field(default_factory=dict)
    agents: dict[str, Forwarding] = field(default_factory=dict)
    sent_job: str = ""
    books_password: str = ""
    # The jobs the outbox listed before: it keeps those of earlier runs.
    earlier: set[str] = field(default_factory=set)

    def account(self) -> str:
        return self.settings.accounts[0]

    def books(self) -> str:
        return BOOKS

    def drafts_of(self, ref: MessageRef) -> list[str]:
        """The ids of the drafts of the account that forward ``ref``."""
        assert self.admin is not None
        found = []
        for draft in self.admin.list_drafts(ref.account_id).items:
            named = self.admin.get_message(ref.account_id, draft.id).reference
            if named and (named.message_id, named.action) == (
                ref.message_id,
                "forward",
            ):
                found.append(draft.id)
        return found

    def jobs(self) -> list[str]:
        """The jobs of the outbox made in this run."""
        assert self.admin is not None
        listed = self.admin.list_outbox(self.account()).items
        return [job.id for job in listed if job.id not in self.earlier]

    def user(self, name: str, send: Grant) -> None:
        """A user of its own: reading, drafts and the keyword, and ``send``."""
        assert self.admin is not None
        reading = Grant((self.account(),), READING)
        made = self.admin.create_user(
            f"live send {name} {secrets.token_hex(3)}", grants=[reading, send]
        )
        token = self.admin.create_token(made.id, "live").secret.get_secret_value()
        self.users[name] = (made.id, token)

    async def forward(self, user: str, stage: str, state: str) -> Forwarding:
        """One run of forwarding over the last days under ``user``, with a
        rule that sends, its state file ``state``."""
        listed = self.folder / "forwarding.json"
        rule = {"keywords": [KEYWORD], "to": [self.books()], "send": True}
        listed.write_text(json.dumps({"rules": [rule]}), encoding="utf-8")
        found = self.settings.model_copy(
            update={
                "stage": stage,
                "forwarding_file": listed,
                "data_dir": self.folder,
                "service_token": SecretStr(self.users[user][1]),
                "service_token_file": None,
            }
        )
        agent = Forwarding(found)
        agent.prepare()
        if state not in self.stores:
            path = self.folder / f"{state}.db"
            self.stores[state] = self.stack.enter_context(Store.open(path))
        self.agents[state] = agent
        async with connect_mailbox(found) as own:
            running = worker(agent, self.stores[state], own)
            await running.backfill(DAYS, again=True)
            await running.drain()
        return agent

    async def follow(self, state: str) -> str | None:
        """The end of the send of ``state``, followed as a pass does until
        the outbox names it or the time is up."""
        agent, store = self.agents[state], self.stores[state]
        metrics = Metrics(agent.name, agent.version, agent.settings.stage)
        end = time.monotonic() + SEND_SECONDS
        async with connect_mailbox(agent.settings) as own:
            while time.monotonic() < end:
                await sends.follow(agent, store, own, metrics)
                ended = [
                    row.ended
                    for row in store.actions(self.refs[PASSED])
                    if row.action == "send_forward" and row.ended
                ]
                if ended:
                    return ended[0]
                await asyncio.sleep(3)
        return None


@contextmanager
def books_inbox(password: str) -> Iterator[imaplib.IMAP4_SSL]:
    """The inbox of books@agents.test over IMAP, with the test CA."""
    context = test_ca_context()
    with imaplib.IMAP4_SSL("127.0.0.1", IMAPS_PORT, ssl_context=context) as imap:
        imap.login(BOOKS, password)
        imap.select("INBOX")
        yield imap


def books_subjects(password: str) -> list[str]:
    with books_inbox(password) as imap:
        _, data = imap.search(None, "ALL")
        found = []
        for number in data[0].split():
            _, parts = imap.fetch(number, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
            raw = parts[0]
            assert isinstance(raw, tuple)
            head = email.message_from_bytes(raw[1])
            found.append(str(head["Subject"]))
        return found


def books_attachments(password: str) -> list[str]:
    """The content types of the attachments of the mail in books, an inline
    forward among them: whether it carries those of the original."""
    with books_inbox(password) as imap:
        _, data = imap.search(None, "ALL")
        found = []
        for number in data[0].split():
            _, parts = imap.fetch(number, "(BODY.PEEK[])")
            raw = parts[0]
            assert isinstance(raw, tuple)
            whole = email.message_from_bytes(raw[1])
            found += [p.get_content_type() for p in whole.walk() if p.get_filename()]
        return found


async def setup(live: Live) -> str:
    url = live.settings.service_url or ""
    granted = admin_client(live.stack, url, TOKEN_NAME)
    live.admin, live.admin_token = granted.client, granted
    live.earlier = set(live.jobs())
    live.books_password = fresh_password("books")
    account, books = (live.account(),), (live.books(),)
    rights = ("send_draft", "list_outbox")
    live.user("narrowed", Grant(account, rights, recipients=books, max_sends_per_day=5))
    live.user("anyone", Grant(account, rights))
    other = ("other@agents.test",)
    live.user("other", Grant(account, rights, recipients=other, max_sends_per_day=5))
    return "three users: narrowed to books, to anyone, to another address"


async def keyword(live: Live) -> str:
    since = date.today() - timedelta(days=DAYS)
    found = await live.mailbox.recent(since, live.settings.accounts, roles=("inbox",))
    checks = {}
    for ref in found:
        message = await live.mailbox.message(ref)
        local = (message.message_id_header or "").strip("<>").split("@")[0]
        if local in (PASSED, UNKNOWN):
            live.refs[local] = ref
            checks[local] = message.sender_check
            await live.mailbox.add_keyword(ref, KEYWORD)
    if checks != {PASSED: "pass", UNKNOWN: "unknown"}:
        raise AssertionError(f"the sender checks are {checks}")
    return f"{KEYWORD} on both invoices, the checks pass and unknown"


async def _refused(live: Live, user: str) -> str:
    try:
        await live.forward(user, "full", user)
    except SendGrantError as exc:
        if live.drafts_of(live.refs[PASSED]):
            raise AssertionError("a draft was made before the end") from None
        return exc.message.partition(": ")[2]
    raise AssertionError("forwarding started under the grant")


async def anyone(live: Live) -> str:
    return f"ends: {await _refused(live, 'anyone')}"


async def other(live: Live) -> str:
    return f"ends: {await _refused(live, 'other')}"


async def suggest(live: Live) -> str:
    await live.forward("narrowed", "suggest", "suggest")
    message = await live.mailbox.message(live.refs[PASSED])
    if len(live.drafts_of(live.refs[PASSED])) != 1 or live.jobs():
        raise AssertionError("not one draft alone")
    if message.has_keyword("agent-forwarded"):
        raise AssertionError("the keyword was set in suggest")
    if live.drafts_of(live.refs[UNKNOWN]):
        raise AssertionError("the invoice whose check is unknown was drafted")
    return "one draft, nothing sent, no keyword, the unknown check not drafted"


async def owners(live: Live) -> str:
    await live.forward("narrowed", "full", "suggest")
    if live.jobs() or len(live.drafts_of(live.refs[PASSED])) != 1:
        raise AssertionError("the draft of suggest was sent")
    return "the draft of suggest is the owner's: not sent"


async def full(live: Live) -> str:
    await live.forward("narrowed", "full", "full")
    ended = await live.follow("full")
    if ended != "sent":
        raise AssertionError(f"the job ended {ended}")
    [live.sent_job] = live.jobs()
    if books_subjects(live.books_password) != [SUBJECT]:
        raise AssertionError(f"books holds {books_subjects(live.books_password)}")
    if "application/pdf" not in books_attachments(live.books_password):
        raise AssertionError("the inline forward lacks the PDF of the original")
    assert live.admin is not None
    copies = live.admin.list_messages(live.account(), folder="sent", subject=SUBJECT)
    if len(copies.items) != 1:
        raise AssertionError(f"{len(copies.items)} copies in the sent folder")
    if len(live.drafts_of(live.refs[PASSED])) != 1:
        raise AssertionError(
            "the draft sent is still there, or the one of suggest gone"
        )
    message = await live.mailbox.message(live.refs[PASSED])
    if not (
        message.has_keyword("agent-forwarded") and message.has_keyword("$forwarded")
    ):
        raise AssertionError(f"the original carries {sorted(message.keywords)}")
    if live.drafts_of(live.refs[UNKNOWN]):
        raise AssertionError("the invoice whose check is unknown was drafted")
    return (
        "sent inline with the PDF of the original: in the inbox of books, the copy "
        "in sent, the draft of suggest kept"
    )


async def again(live: Live) -> str:
    await live.forward("narrowed", "full", "full")
    await live.forward("narrowed", "full", "fresh")
    if len(live.jobs()) != 1 or books_subjects(live.books_password) != [SUBJECT]:
        raise AssertionError("a second run or a new state file sent again")
    return "a second run and a new state file send nothing"


async def job_right(live: Live) -> str:
    """Which right reads a job: the user narrowed holds list_outbox, one
    with get_outbox_job alone is asked as well."""
    assert live.admin is not None
    account = (live.account(),)
    live.user(
        "reader",
        Grant(
            account,
            ("send_draft", "get_outbox_job"),
            recipients=(live.books(),),
            max_sends_per_day=5,
        ),
    )
    said = []
    for name in ("narrowed", "reader"):
        url = live.settings.service_url or ""
        with SyncMailboxClient(
            base_url=url, token=live.users[name][1], allow_http=True
        ) as client:
            try:
                client.get_outbox_job(live.account(), live.sent_job)
                said.append(f"{name}: read")
            except ApiError as exc:
                said.append(f"{name}: {exc.status}")
    return "list_outbox and get_outbox_job: " + ", ".join(said)


async def clean(live: Live) -> str:
    """Remove what the run made, each on its own, whatever another met,
    and revoke the token last."""
    left: list[str] = []

    def step(what: str, work: Callable[[], int]) -> int:
        try:
            return work()
        except (ApiError, imaplib.IMAP4.error, OSError) as exc:
            left.append(f"{what} ({type(exc).__name__})")
            return 0

    try:
        step("the mail of books", lambda: _empty_books(live))
        if live.admin is None:
            return "nothing made"
        copies = step("the copies", lambda: _delete_copies(live))
        drafts = step("the drafts", lambda: _delete_drafts(live))
        step("the keywords", lambda: _keywords_off(live))
        for name, (user_id, _) in list(live.users.items()):
            step(f"user {name}", partial(_delete_user, live, user_id))
        live.users.clear()
    finally:
        if live.admin_token is not None:
            live.admin_token.revoke()
            live.admin_token = None
    if left:
        raise AssertionError(f"left behind: {', '.join(left)}")
    return (
        f"books emptied, {copies} copy and {drafts} drafts deleted, "
        "keywords off, users and token gone"
    )


def _empty_books(live: Live) -> int:
    if not live.books_password:
        return 0
    with books_inbox(live.books_password) as imap:
        _, data = imap.search(None, "ALL")
        numbers = data[0].split()
        if numbers:
            imap.store("1:*", "+FLAGS", "\\Deleted")
            imap.expunge()
    return len(numbers)


def _delete_copies(live: Live) -> int:
    assert live.admin is not None
    account = live.account()
    copies = live.admin.list_messages(account, folder="sent", subject=SUBJECT).items
    for copy in copies:
        live.admin.delete_message(account, copy.id, permanent=True)
    return len(copies)


def _delete_drafts(live: Live) -> int:
    assert live.admin is not None
    drafts = [d for ref in live.refs.values() for d in live.drafts_of(ref)]
    for draft in drafts:
        live.admin.delete_draft(live.account(), draft)
    return len(drafts)


def _keywords_off(live: Live) -> int:
    assert live.admin is not None
    marks = [KEYWORD, "agent-forwarded", "$forwarded"]
    refs = [ref.message_id for ref in live.refs.values()]
    if refs:
        live.admin.update_messages(live.account(), refs, remove_keywords=marks)
    return len(refs)


def _delete_user(live: Live, user_id: str) -> int:
    assert live.admin is not None
    live.admin.delete_user(user_id)
    return 1


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("users of its own", setup),
    ("the keyword set by hand", keyword),
    ("a grant to anyone", anyone),
    ("a grant to another address", other),
    ("forwarding in suggest", suggest),
    ("full on the state of suggest", owners),
    ("forwarding in full", full),
    ("again", again),
    ("the right to read a job", job_right),
    ("put back", clean),
]


async def run(settings: Settings) -> int:
    async with connect_mailbox(settings) as mailbox:
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            live = Live(settings, mailbox, Path(folder), stack)
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                if live.users or live.admin_token is not None:
                    print(f"         {await clean(live)}")
    return 1 if failed else 0


if __name__ == "__main__":
    found = parse_settings("forwarding_send", "The live check of a forward sent.")
    sys.exit(asyncio.run(run(found)))
