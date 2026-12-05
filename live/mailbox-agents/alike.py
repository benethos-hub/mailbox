"""The live check of the recognizer ``alike`` of categorization, against the
test account of containers/live/mailbox-agents/. It WRITES to that
account: it sends invented mails into it and deletes them at the end.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    docker compose -p mailbox-agents-live --profile embed-gpu --profile embed-cpu \\
        up -d llama-embed-gpu llama-embed-cpu
    uv run python live/mailbox-agents/alike.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

books@agents.test, which gets a fresh password for it, sends notices of
an invented energy supplier that differ in a number and a date, and one
personal letter unlike them. ``categorization`` runs in ``shadow`` with a
list of one dimension that names ``alike``, the chat model the hosted
alias of agent.env, the embeddings ``mail-embedder`` on the card:

1. With the control share at 100 every mail asks the model, and each
   checked answer becomes an example. The third notice records what the
   two before it said.
2. With the control share at 0 a new notice takes their category with the
   match ``alike``: a step ``embedding`` and no step ``model``.
3. ``mail-embedder-cpu`` in place of it: the examples are embedded anew
   where the model it reports differs, and a further notice still takes
   the category without a chat call.

Only the invented mails are read, and in ``shadow`` no keyword is set.
It prints counts alone. Each check says ok or FAILED, and the exit code
is 1 if one failed. Never point it at an account that is not a test
account.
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
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from agents_common import (  # beside this script
    DAYS,
    connect_mailbox,
    mail,
    open_gateway,
    parse_settings,
    run_checks,
)
from agents_common.administration import admin_token
from agents_common.stalwart import SMTPS_PORT, fresh_password, test_ca_context

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.runtime.rebuild import rebuild
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import Store
from benethos_mailbox_client import ApiError, SyncMailboxClient

ME = "agents@agents.test"
BOOKS = "books@agents.test"
TOKEN_NAME = "live alike"
GPU = "mail-embedder"
CPU = "mail-embedder-cpu"
METER = "Meter"
LIST = {
    "dimensions": [
        {
            "name": "kind",
            "alike": True,
            "categories": [
                {
                    "name": METER,
                    "topic": "Notices of an energy supplier about a meter "
                    "reading or the monthly payment",
                },
                {
                    "name": "Private",
                    "topic": "Personal letters of friends or family, such as "
                    "an invitation",
                },
            ],
        }
    ]
}
# How long the invented mails may take to arrive.
ARRIVAL = 60


def _notice(number: int) -> EmailMessage:
    found = EmailMessage()
    found["From"] = "Wattwerk Zählerservice <zaehler@wattwerk.example>"
    found["To"] = ME
    found["Subject"] = f"Ihr Zählerstand vom {number:02d}. Dezember"
    found["Date"] = format_datetime(mail.NOW)
    found["Message-ID"] = f"<alike-notice-{number}@invented.example>"
    found.set_content(
        "Guten Tag,\n\n"
        f"wir haben für Ihren Zähler 4711-{300 + number} den Stand "
        f"{18000 + 137 * number} kWh zum {number:02d}.12.2026 erfasst. Ihr "
        f"monatlicher Abschlag bleibt bei {60 + number},00 EUR.\n\n"
        "Ihr Wattwerk-Team"
    )
    return found


def _letter() -> EmailMessage:
    found = EmailMessage()
    found["From"] = "Lena Brandt <lena@friends.example>"
    found["To"] = ME
    found["Subject"] = "Grillen am Samstag?"
    found["Date"] = format_datetime(mail.NOW)
    found["Message-ID"] = "<alike-letter@invented.example>"
    found.set_content(
        "Hallo,\n\nwir grillen am Samstag ab sechs bei uns im Garten. Magst "
        "du kommen? Bring gern jemanden mit.\n\nLiebe Grüße, Lena"
    )
    return found


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    gateway: Gateway
    folder: Path
    stack: ExitStack
    # The invented mails by the name in their Message-ID.
    sent: dict[str, MessageRef] = field(default_factory=dict)
    admin: SyncMailboxClient | None = None
    admin_token: tuple[str, str] | None = None
    password: str = ""
    store: Store | None = None

    @property
    def account(self) -> str:
        return self.settings.accounts[0]

    @property
    def state(self) -> Store:
        assert self.store is not None
        return self.store

    def agent(self, embedder: str, percent: int) -> Categorization:
        listed = self.folder / "alike.json"
        listed.write_text(json.dumps(LIST), encoding="utf-8")
        found = self.settings.model_copy(
            update={
                "stage": "shadow",
                "categorization_file": listed,
                "data_dir": self.folder,
                "embedding_model": embedder,
                "alike_check_percent": percent,
            }
        )
        agent = Categorization(found)
        agent.prepare()
        return agent

    async def decide(self, names: list[str], embedder: str, percent: int) -> None:
        """The mails of ``names``, in order, decided one at a time."""
        now = datetime.now(UTC)
        for name in names:
            self.state.enqueue(self.sent[name], now)
            now += timedelta(seconds=1)
        found = Worker(
            agent=self.agent(embedder, percent),
            store=self.state,
            mailbox=self.mailbox,
            gateway=self.gateway,
            now=lambda: datetime.now(UTC),
            embedder=self.gateway,
        )
        await found.drain()

    def steps(self, name: str, step: str) -> int:
        return sum(s.step == step for s in self.state.steps(self.sent[name]))

    def decision(self, name: str) -> dict[str, str]:
        found = [s for s in self.state.steps(self.sent[name]) if s.step == "decision"]
        if not found:
            raise AssertionError(f"{name} was not decided")
        details: dict[str, str] = found[-1].result.get("details", {})
        return {**details, "label": str(found[-1].result.get("label"))}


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
    live.stack.callback(_revoke, live)
    live.password = fresh_password("books")
    live.store = live.stack.enter_context(Store.open(live.folder / "alike.db"))
    return "a token of the administrator, a state of its own"


async def _send(live: Live, *messages: EmailMessage) -> str:
    wanted = {mail.local(m["Message-ID"]) for m in messages}
    with smtplib.SMTP_SSL(
        "127.0.0.1", SMTPS_PORT, context=test_ca_context(), timeout=30
    ) as smtp:
        smtp.login(BOOKS, live.password)
        for message in messages:
            smtp.send_message(message, from_addr=BOOKS, to_addrs=[ME])
    end = time.monotonic() + ARRIVAL
    while time.monotonic() < end:
        since = date.today() - timedelta(days=DAYS)
        found = await live.mailbox.recent(
            since, live.settings.accounts, roles=("inbox",)
        )
        for ref in found:
            if ref in live.sent.values():
                continue
            found_message = await live.mailbox.message(ref)
            name = mail.local(found_message.message_id_header)
            if name in wanted:
                live.sent[name] = ref
        if wanted <= set(live.sent):
            return f"{len(wanted)} in the inbox, sent by {BOOKS}"
        await asyncio.sleep(3)
    raise AssertionError(f"the mails did not arrive in {ARRIVAL} seconds")


async def send_first(live: Live) -> str:
    return await _send(live, *(_notice(n) for n in (1, 2, 3)), _letter())


async def measure(live: Live) -> str:
    names = ["alike-notice-1", "alike-notice-2", "alike-notice-3", "alike-letter"]
    await live.decide(names, GPU, 100)
    asked = sum(live.steps(n, "model") for n in names)
    embedded = sum(live.steps(n, "embedding") for n in names)
    examples = live.state.count_examples()
    if asked != 4 or embedded != 4:
        raise AssertionError(f"{asked} model steps and {embedded} embeddings, 4 each")
    third = live.decision("alike-notice-3")
    if third.get("alike") != third["label"] or third["label"] != METER:
        raise AssertionError("the third notice records no agreement with the model")
    letter = live.decision("alike-letter")
    if "alike" in letter:
        raise AssertionError("the letter found earlier decisions alike")
    return (
        f"4 model steps, 4 embeddings, {examples} examples, the third notice "
        "decided by the model as the two before it"
    )


async def settle(live: Live) -> str:
    await _send(live, _notice(4))
    await live.decide(["alike-notice-4"], GPU, 0)
    said = live.decision("alike-notice-4")
    asked = live.steps("alike-notice-4", "model")
    if said.get("match") != "alike" or said["label"] != METER or asked:
        raise AssertionError(f"match {said.get('match')}, {asked} model steps")
    return (
        f"the new notice by {said['neighbours']} earlier decisions, lowest "
        f"similarity {said['similarity']}, 1 embedding, 0 model steps"
    )


async def on_the_cpu(live: Live) -> str:
    agent = live.agent(CPU, 0)
    counts = await rebuild(
        agent=agent,
        store=live.state,
        reader=live.mailbox,
        embedder=live.gateway,
        alias=CPU,
        now=lambda: datetime.now(UTC),
    )
    await _send(live, _notice(5))
    await live.decide(["alike-notice-5"], CPU, 0)
    said = live.decision("alike-notice-5")
    asked = live.steps("alike-notice-5", "model")
    if said.get("match") != "alike" or asked:
        raise AssertionError(f"match {said.get('match')}, {asked} model steps")
    return (
        f"rebuild: {counts.rebuilt} rebuilt, {counts.gone} gone, "
        f"{counts.skipped} skipped, {counts.left} left; the next notice by "
        f"{said['neighbours']} earlier decisions, lowest similarity "
        f"{said['similarity']}, 0 model steps"
    )


def _revoke(live: Live) -> None:
    """Revoke the token of the administrator the check made, once."""
    if live.admin is not None and live.admin_token is not None:
        made, live.admin_token = live.admin_token, None
        live.admin.revoke_token(*made)


async def clean(live: Live) -> str:
    """Delete the invented mails, each on its own, and revoke the token
    whatever a delete met."""
    deleted, left = 0, 0
    try:
        if live.admin is not None:
            for ref in list(live.sent.values()):
                try:
                    live.admin.delete_message(
                        live.account, ref.message_id, permanent=True
                    )
                except ApiError:
                    left += 1
                else:
                    deleted += 1
            live.sent.clear()
    finally:
        _revoke(live)
    if left:
        raise AssertionError(f"{deleted} invented mails deleted, {left} not")
    return f"{deleted} invented mails deleted, token gone"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("a token and a state", setup),
    ("three notices and a letter", send_first),
    ("control share 100, on the card", measure),
    ("control share 0, a new notice", settle),
    ("rebuilt on the CPU, a further notice", on_the_cpu),
    ("put back", clean),
]


async def run(settings: Settings) -> int:
    # The hosted chat model, as docs/LIVE.md says: the embedding model on
    # the card leaves no room for the local one.
    settings = settings.model_copy(update={"model": "mail-classifier"})
    async with connect_mailbox(settings) as mailbox, open_gateway(settings) as gateway:
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            live = Live(settings, mailbox, gateway, Path(folder), stack)
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                if live.sent or live.admin_token is not None:
                    print(f"         {await clean(live)}")
    return 1 if failed else 0


if __name__ == "__main__":
    found = parse_settings("alike", "The live check of categorization by likeness.")
    sys.exit(asyncio.run(run(found)))
