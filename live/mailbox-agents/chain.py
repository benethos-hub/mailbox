"""The live check of two instances of the agent categorization, the actor
filing and the agent summarizing that hand a message on by keywords,
against the test account of
containers/live/mailbox-agents/. It WRITES to that account and puts the
mail back.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/chain.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

It runs the example lists of containers/live/mailbox-agents/chain/, each
process with a state file of its own: ``partner`` in ``suggest`` over the
inbox of the last weeks, which sets a keyword per partner and its sign,
``bookkeeping`` in ``suggest``, which asks the model of the settings whether
each message is an invoice and sets ``agent-invoice`` and its sign, and the
actor ``filing`` in ``full`` with filing.example.json, which waits for the
sign of ``bookkeeping`` in the feed and moves the mail of a partner, an
invoice below it into ``Invoices``. The agent ``summarizing`` in
``suggest`` waits for the same sign and sums up each message after
``bookkeeping``, wherever ``filing`` moved it. ``check`` would find no
circle among the four.
Then a partner keyword set by hand on the invoice of a sender in no group
reaches ``bookkeeping`` without a new model call and ``filing`` moves it once,
and a second correction moves nothing. Then it moves every message back
and takes every keyword off. The folders made stay. Each check says ok or
FAILED, and the exit code is 1 if one failed. Never point it at an
account that is not a test account.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parseaddr
from pathlib import Path

from agents_common import (  # beside this script
    DAYS,
    LIVE,
    Snapshot,
    connect_mailbox,
    inbox_snapshot,
    mail,
    mail_gold,
    open_gateway,
    parse_settings,
    put_back,
    run_checks,
    snapshot,
    worker,
)

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.filing.agent import Filing
from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.contract import Agent, chain_problems
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import Store

LISTS = LIVE / "chain"
# Each process and its stage: two instances of categorization, then filing
# and summarizing, both behind bookkeeping.
PROCESSES = (
    ("partner", "suggest"),
    ("bookkeeping", "suggest"),
    ("filing", "full"),
    ("summarizing", "suggest"),
)
# The sign of bookkeeping, which filing and summarizing wait for.
SIGN = "agent-categorized-bookkeeping"
# The partners of the example list, by sender.
PARTNERS = {
    "billing@cloudhost.example": "cloudhost",
    "rechnung@telco.example": "telco",
}
# How long the feed may take to name a change: measured about 9 seconds.
SETTLE_SECONDS = 120


def _gold() -> tuple[set[str], str]:
    """The senders of the invoices of mail.py in the inbox, and the one of
    them in no group of the example list."""
    senders = set()
    for folder, _, message in mail.messages("me@invented.example"):
        labels = mail_gold.GOLD.get(mail.local(str(message["Message-ID"])), {})
        if folder == "inbox" and labels.get("invoices", ("",))[0] == "invoice":
            senders.add(parseaddr(str(message["From"]))[1])
    stranger = sorted(s for s in senders if s not in PARTNERS and "paperworks" not in s)
    return senders, stranger[0]


INVOICE_SENDERS, STRANGER = _gold()


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    folder: Path
    stack: ExitStack
    gateway_stack: AsyncExitStack
    workers: dict[str, Worker] = field(default_factory=dict)
    before: Snapshot = field(default_factory=dict)
    senders: dict[MessageRef, str] = field(default_factory=dict)
    calls_after_bookkeeping: int = 0
    put_back_done: bool = False

    @property
    def keywords(self) -> tuple[str, ...]:
        found: set[str] = set()
        for one in self.workers.values():
            found |= one.agent.keywords()
        return tuple(sorted(found))

    async def start(self) -> None:
        """A worker for each process, the feed started at now."""
        for name, stage in PROCESSES:
            agent: Agent
            if name == "summarizing":
                agent = Summarizing(
                    self.settings.model_copy(
                        update={
                            "stage": stage,
                            "summarizing_keywords": [SIGN],
                            "data_dir": self.folder,
                        }
                    )
                )
            elif name == "filing":
                agent = Filing(
                    self.settings.model_copy(
                        update={
                            "stage": stage,
                            "filing_file": LISTS / "filing.example.json",
                            "data_dir": self.folder,
                        }
                    )
                )
            else:
                agent = Categorization(
                    self.settings.model_copy(
                        update={
                            "stage": stage,
                            "instance": name,
                            "categorization_file": LISTS
                            / f"categorization.{name}.example.json",
                            "data_dir": self.folder,
                        }
                    )
                )
            agent.prepare()
            gateway = None
            if agent.asks_model():
                gateway = await self.gateway_stack.enter_async_context(
                    open_gateway(agent.settings)
                )
            store = self.stack.enter_context(Store.open(self.folder / f"{name}.db"))
            self.workers[name] = worker(agent, store, self.mailbox, gateway)
            await self.workers[name].run_pass()

    async def settle(self, *names: str) -> None:
        """Passes of the instances ``names`` until the inbox stands still
        for two rounds: the feed names a change some seconds later."""
        started, still, last = asyncio.get_running_loop().time(), 0, None
        while asyncio.get_running_loop().time() - started < SETTLE_SECONDS:
            for name in names:
                await self.workers[name].run_pass()
            now = await snapshot(self.mailbox, self.before)
            still = still + 1 if now == last else 0
            if still >= 2:
                return
            last = now
            await asyncio.sleep(6)

    def calls(self) -> int:
        store = self.workers["bookkeeping"].store
        return store.model_calls_since(datetime(2000, 1, 1, tzinfo=UTC))

    async def keywords_of(self, sender: str) -> list[set[str]]:
        refs = [ref for ref, found in self.senders.items() if found == sender]
        now = await snapshot(self.mailbox, refs)
        return [set(keywords) for _, keywords in now.values()]


async def before(live: Live) -> str:
    live.before = await inbox_snapshot(live.mailbox, live.settings)
    for ref in live.before:
        message = await live.mailbox.message(ref)
        live.senders[ref] = message.sender.email.lower() if message.sender else ""
    await live.start()
    return f"{len(live.before)} messages in the inbox, two instances and filing started"


async def partner(live: Live) -> str:
    await live.workers["partner"].backfill(DAYS)
    await live.workers["partner"].drain()
    for sender, name in PARTNERS.items():
        for keywords in await live.keywords_of(sender):
            wanted = {f"agent-partner-{name}", "agent-categorized-partner"}
            if not wanted <= keywords:
                raise AssertionError(f"a message of {name} lacks its keywords")
    return f"partner keywords on the mail of {len(PARTNERS)} partners"


async def bookkeeping(live: Live) -> str:
    await live.workers["bookkeeping"].backfill(DAYS)
    await live.workers["bookkeeping"].drain()
    await live.settle("bookkeeping")
    marked = 0
    for sender in INVOICE_SENDERS:
        for keywords in await live.keywords_of(sender):
            marked += "agent-invoice" in keywords
    stranger = await live.keywords_of(STRANGER)
    if not any("agent-invoice" in k for k in stranger):
        raise AssertionError("the invoice of a sender in no group lacks agent-invoice")
    live.calls_after_bookkeeping = live.calls()
    return (
        f"{marked} messages of the gold invoice senders marked, the invoice of a "
        f"sender in no group among them, {live.calls_after_bookkeeping} model calls"
    )


async def filing(live: Live) -> str:
    await live.settle("bookkeeping", "filing")
    moved = [
        a
        for a in live.workers["filing"].store.actions()
        if a.action == "move_to_folder" and a.executed
    ]
    targets = sorted({a.argument for a in moved})
    wanted = {"Providers/CloudHost/Invoices", "Providers/Telco/Invoices"}
    if not wanted <= set(targets):
        raise AssertionError(
            f"moved to {targets}, {sorted(wanted)} expected among them"
        )
    if len(moved) != len({a.ref for a in moved}):
        raise AssertionError("a message was moved twice")
    return f"{len(moved)} moved, into {targets}"


async def together(live: Live) -> str:
    """The four read together, as ``check`` reads them."""
    found = chain_problems({w.agent.label: w.agent for w in live.workers.values()})
    if found.circles or found.notes:
        raise AssertionError(f"{[*found.circles, *found.notes]}")
    return f"{len(live.workers)} agents, no circle, every keyword waited for is set"


async def summarizing(live: Live) -> str:
    """summarizing behind bookkeeping: every message with its sign summed
    up, none without it."""
    await live.settle("bookkeeping", "filing", "summarizing")
    store = live.workers["summarizing"].store
    decided = {
        row.ref
        for row in store.messages(None, 1000)
        if any(s.step == "decision" for s in store.steps(row.ref))
    }
    now = await snapshot(live.mailbox, live.before)
    signed = {ref for ref, (_, keywords) in now.items() if SIGN in keywords}
    if decided != signed:
        raise AssertionError(
            f"{len(decided)} summed up, {len(signed)} with the sign of bookkeeping"
        )
    marked = sum("agent-summarized" in now[ref][1] for ref in decided)
    if marked != len(decided):
        raise AssertionError(f"{marked} of {len(decided)} carry agent-summarized")
    moved = sum(now[ref][0] != live.before[ref][0] for ref in decided)
    return f"{len(decided)} summed up after bookkeeping, {moved} of them filed before"


async def by_hand(live: Live) -> str:
    """A partner keyword set by hand on the invoice of a stranger, then
    corrected again."""
    ref = next(r for r, s in live.senders.items() if s == STRANGER)
    await live.mailbox.add_keyword(ref, "agent-partner-telco")
    await live.settle("bookkeeping", "filing")
    message = await live.mailbox.message(ref)
    if [f.path for f in message.folders] != ["Providers/Telco/Invoices"]:
        raise AssertionError("the corrected invoice was not filed below Telco")
    await live.mailbox.remove_keyword(ref, "agent-partner-telco")
    await live.mailbox.add_keyword(ref, "agent-partner-cloudhost")
    await live.settle("bookkeeping", "filing")
    message = await live.mailbox.message(ref)
    if [f.path for f in message.folders] != ["Providers/Telco/Invoices"]:
        raise AssertionError("a second correction moved the message again")
    if live.calls() != live.calls_after_bookkeeping:
        raise AssertionError("a correction asked the model again")
    return "filed below Telco once, the second correction moved nothing, no call"


async def put_back_check(live: Live) -> str:
    keywords = (*live.keywords, "agent-partner-cloudhost", "agent-partner-telco")
    moved = await put_back(live.mailbox, live.before, *keywords)
    live.put_back_done = True
    after = await snapshot(live.mailbox, live.before)
    if after != live.before:
        changed = sum(after.get(ref) != was for ref, was in live.before.items())
        raise AssertionError(f"{changed} messages are not as they were")
    return f"{moved} messages back in the inbox, keywords off"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("the inbox before", before),
    ("partner in suggest", partner),
    ("bookkeeping in suggest", bookkeeping),
    ("filing in full", filing),
    ("the four read together", together),
    ("summarizing behind bookkeeping", summarizing),
    ("a partner corrected by hand", by_hand),
    ("the mail put back", put_back_check),
]


async def run(settings: Settings) -> int:
    async with connect_mailbox(settings) as mailbox, AsyncExitStack() as gateways:
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            live = Live(settings, mailbox, Path(folder), stack, gateways)
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                if not live.put_back_done and live.before:
                    keywords = (
                        *live.keywords,
                        "agent-partner-cloudhost",
                        "agent-partner-telco",
                    )
                    moved = await put_back(live.mailbox, live.before, *keywords)
                    if moved:
                        print(f"         {moved} messages back in the inbox")
    return 1 if failed else 0


if __name__ == "__main__":
    found = parse_settings(
        "chain",
        "The live check of two instances of categorization, filing and summarizing.",
    )
    sys.exit(asyncio.run(run(found)))
