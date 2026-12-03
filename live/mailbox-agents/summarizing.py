"""The live check of the agent summarizing, against the test account of
containers/live/mailbox-agents/. It WRITES keywords to that account and
takes them off again.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/summarizing.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

It runs ``summarizing`` over the inbox of the last weeks, each run with a
state file of its own and every mail given to the model, however short:
in ``shadow`` with the form ``card``, which must change nothing in the
mailbox, then in ``suggest``, which sets the keyword ``agent-summarized``
on every mail it decided and moves none. The cockpit, started as a
process on the state of that run, shows the fields of a card on the page
of the instance. Then the forms ``quotes`` and ``text`` and the unit
``thread`` in ``shadow``: each decision holds only the fields of its
form, and the earlier mail of the one thread of the invented mail is
read beside the answer to it. Last it takes the keyword off. Each check
says ok or FAILED, and the exit code is 1 if one failed. Never point it
at an account that is not a test account.

Every run asks the model of the settings once for each mail of the
inbox, five runs in all. The labels the model gives are counted against
the gold labels of mail.py, not checked one by one: how well the model
summarizes is measured by ``eval``.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from agents_common import (  # beside this script
    ENV,
    Snapshot,
    agents_command,
    clean_environment,
    connect_mailbox,
    inbox_snapshot,
    live_settings,
    mail,
    open_gateway,
    put_back,
    run_checks,
    snapshot,
    worker,
)
from common.processes import free_port

from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.agents.summarizing.schema import CARD, PASSAGES, TEXT
from benethos_mailbox_agents.agents.summarizing.thread import earlier
from benethos_mailbox_agents.contract import Action
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import ActionRow, Store

KEYWORD = "agent-summarized"
# The one thread of the invented mail: a reply in the inbox to a mail of
# the sent folder.
REPLY = "reply-partner"
# The fields each form may hold.
FORM_FIELDS = {
    "card": frozenset(CARD),
    "quotes": frozenset(PASSAGES),
    "text": frozenset({TEXT, *PASSAGES[1:]}),
}
SECRET = "live-summarizing-secret-value"  # pragma: allowlist secret
# How long the cockpit may take to open its port, and a page to answer.
START_SECONDS = 30
PAGE = 120


@dataclass
class Live:
    settings: Settings
    env_file: Path
    mailbox: Mailbox
    folder: Path
    before: Snapshot = field(default_factory=dict)
    # The local part of the Message-ID of each message of the inbox.
    names: dict[MessageRef, str] = field(default_factory=dict)
    put_back_done: bool = False

    async def summarize(
        self, name: str, stage: str, form: str = "card", unit: str = "message"
    ) -> tuple[list[ActionRow], dict[MessageRef, dict[str, Any]]]:
        """One run of summarizing over the inbox of the last days, with its
        state file in the folder ``name``. Answers its actions and the
        decision it stored last for each message."""
        data = self.folder / name
        data.mkdir()
        found = self.settings.model_copy(
            update={
                "stage": stage,
                "data_dir": data,
                "summarizing_form": form,
                "summarizing_unit": unit,
                "summarizing_min_characters": 0,
            }
        )
        agent = Summarizing(found)
        agent.prepare()
        async with open_gateway(found) as gateway:
            with Store.open(data / "summarizing.db") as store:
                running = worker(agent, store, self.mailbox, gateway)
                await running.backfill(30)
                await running.drain()
                decided = {}
                for row in store.messages(None, 1000):
                    steps = [s for s in store.steps(row.ref) if s.step == "decision"]
                    if steps:
                        decided[row.ref] = steps[-1].result
                return store.actions(), decided


def _gold() -> dict[str, str]:
    """The gold label of summarizing for each message of mail.py that has
    one, by the local part of its Message-ID."""
    return {
        name: labels["summarizing"][0]
        for name, labels in mail.GOLD.items()
        if "summarizing" in labels
    }


def _as_gold(live: Live, decided: dict[MessageRef, dict[str, Any]]) -> str:
    gold = _gold()
    named = {live.names.get(ref, ""): result for ref, result in decided.items()}
    same = sum(
        named[name]["label"] == label for name, label in gold.items() if name in named
    )
    counted = Counter(str(r["label"]) for r in decided.values())
    return f"{dict(sorted(counted.items()))}, {same} of {len(gold)} as the gold"


def _fields_of(decided: dict[MessageRef, dict[str, Any]], form: str) -> int:
    """How many decisions hold a field, each only fields of ``form``."""
    allowed = FORM_FIELDS[form]
    with_fields = 0
    for result in decided.values():
        fields = set(result.get("fields") or {})
        if fields - allowed:
            raise AssertionError(f"fields of another form: {sorted(fields - allowed)}")
        with_fields += bool(fields)
    if not with_fields:
        raise AssertionError(f"no decision of the form {form} holds a field")
    return with_fields


async def before(live: Live) -> str:
    live.before = await inbox_snapshot(live.mailbox, live.settings)
    for ref in live.before:
        message = await live.mailbox.message(ref)
        live.names[ref] = mail.local(message.message_id_header)
    return f"{len(live.before)} messages in the inbox"


async def shadow(live: Live) -> str:
    actions, decided = await live.summarize("shadow", "shadow")
    if len(decided) != len(live.before):
        raise AssertionError(f"{len(decided)} of {len(live.before)} decided")
    if any(a.executed for a in actions):
        raise AssertionError("an action was carried out in shadow")
    if await inbox_snapshot(live.mailbox, live.settings) != live.before:
        raise AssertionError("the mailbox changed in shadow")
    with_fields = _fields_of(decided, "card")
    return (
        f"{_as_gold(live, decided)}, {with_fields} with fields, "
        f"{len(actions)} keywords recorded, nothing changed"
    )


async def suggest(live: Live) -> str:
    actions, decided = await live.summarize("suggest", "suggest")
    if {a.action for a in actions} != {Action.ADD_KEYWORD.value}:
        raise AssertionError(f"actions: {sorted({a.action for a in actions})}")
    after = await snapshot(live.mailbox, live.before)
    moved = sum(after[ref][0] != was[0] for ref, was in live.before.items())
    if moved:
        raise AssertionError(f"{moved} messages left their folder")
    carrying = sum(KEYWORD in {k.casefold() for k in after[ref][1]} for ref in decided)
    if carrying != len(decided):
        raise AssertionError(f"{carrying} of {len(decided)} carry {KEYWORD}")
    return f"{KEYWORD} on all {carrying} decided, nothing moved"


def _signed_in(client: httpx.Client) -> None:
    page = client.get("/login")
    start = page.text.find('name="nonce" value="')
    if start < 0:
        raise AssertionError("the sign-in page holds no nonce")
    nonce = page.text[start + len('name="nonce" value="') :].split('"', 1)[0]
    answer = client.post("/login", data={"secret": SECRET, "nonce": nonce})
    if answer.headers.get("location") != "/":
        raise AssertionError("the secret did not sign in")


def _instance_page(live: Live, data: Path) -> str:
    """The page of the instance summarizing in the cockpit, started as a
    process on the state files of ``data``."""
    port = free_port()
    secret = live.folder / "cockpit_secret"
    secret.write_text(SECRET, encoding="utf-8")
    process = subprocess.Popen(
        agents_command(live.env_file, "cockpit"),
        env=clean_environment(
            data_dir=str(data),
            cockpit_port=str(port),
            cockpit_secret_file=str(secret),
        ),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(START_SECONDS * 10):
            try:
                httpx.get(f"{url}/login", timeout=1)
                break
            except httpx.TransportError:
                if process.poll() is not None:
                    said = process.stderr.read() if process.stderr else ""
                    raise AssertionError(f"the cockpit ended: {said}") from None
                time.sleep(0.1)
        with httpx.Client(base_url=url, timeout=PAGE) as client:
            _signed_in(client)
            return client.get("/agents/summarizing").text
    finally:
        process.terminate()
        process.wait(timeout=10)


async def cockpit(live: Live) -> str:
    data = live.folder / "suggest"
    with Store.open(data / "summarizing.db", read_only=True) as store:
        shown = []
        for row in store.messages(None, 50):
            steps = [s for s in store.steps(row.ref) if s.step == "decision"]
            fields = steps[-1].result.get("fields") if steps else None
            if fields:
                shown.append(next(iter(sorted(fields.items()))))
    if not shown:
        raise AssertionError("no decision of the run in suggest holds a field")
    page = html.unescape(_instance_page(live, data))
    if "Fields" not in page:
        raise AssertionError("the page of the instance shows no column Fields")
    missing = [name for name, value in shown if f"{name}: {value}"[:40] not in page]
    if missing:
        raise AssertionError(f"{len(missing)} rows do not show their fields")
    return f"the page shows the fields of {len(shown)} rows"


async def quotes(live: Live) -> str:
    _, decided = await live.summarize("quotes", "shadow", form="quotes")
    return f"{_fields_of(decided, 'quotes')} of {len(decided)} with passages"


async def text(live: Live) -> str:
    _, decided = await live.summarize("text", "shadow", form="text")
    with_text = sum(TEXT in (r.get("fields") or {}) for r in decided.values())
    with_fields = _fields_of(decided, "text")
    return f"{with_fields} of {len(decided)} with fields, {with_text} with a paragraph"


async def thread(live: Live) -> str:
    [reply] = [ref for ref, name in live.names.items() if name == REPLY]
    message = await live.mailbox.message(reply)
    given = await earlier(message, live.mailbox)
    if len(given) != 1:
        raise AssertionError(f"{len(given)} earlier mails of the thread, 1 expected")
    _, decided = await live.summarize("thread", "shadow", unit="thread")
    if reply not in decided:
        raise AssertionError("the reply was not decided")
    return (
        f"one earlier mail beside the reply, {len(decided)} decided, "
        f"the reply {decided[reply]['label']}"
    )


async def put_back_check(live: Live) -> str:
    moved = await put_back(live.mailbox, live.before, KEYWORD)
    live.put_back_done = True
    if moved:
        raise AssertionError(f"{moved} messages had to be moved back")
    if await snapshot(live.mailbox, live.before) != live.before:
        raise AssertionError("the mail is not as it was")
    return "the keyword off"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("the inbox before", before),
    ("the form card in shadow", shadow),
    ("the form card in suggest", suggest),
    ("the fields in the cockpit", cockpit),
    ("the form quotes", quotes),
    ("the form text", text),
    ("the unit thread", thread),
    ("the mail put back", put_back_check),
]


async def run(settings: Settings, env_file: Path) -> int:
    async with connect_mailbox(settings) as mailbox:
        with tempfile.TemporaryDirectory() as folder:
            live = Live(settings, env_file.resolve(), mailbox, Path(folder))
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                # A check that failed or a run cut short leaves no keyword.
                if not live.put_back_done and live.before:
                    await put_back(live.mailbox, live.before, KEYWORD)
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="The live check of summarizing.")
    parser.add_argument("--env-file", type=Path, default=ENV)
    args = parser.parse_args()
    found = live_settings(args.env_file, "summarizing")
    sys.exit(asyncio.run(run(found, args.env_file)))
