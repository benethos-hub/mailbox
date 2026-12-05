"""The live check of the actor handover, against the live setup of
containers/live/mailbox-agents/ and its gateway, LiteLLM. It WRITES
keywords to the test account and takes them off again. In the mailbox
service it makes two users and a token of the administrator, in the
gateway it enters two agents, and deletes all of them at the end.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/handover.py --host ADDRESS
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

A small agent of its own takes messages at ``--host`` on port 38471 and
keeps what came (``agents_common/receiver.py``). ``--host`` is an
address of this machine the gateway's container reaches: under WSL, the
default route of the distro. It is entered in the gateway with a token
of this run as its static header, and a second agent at a port where
nothing answers. Then, each process with a state file of its own:

1. ``bookkeeping`` in ``suggest`` asks the model of the settings about
   the inbox of the last weeks and sets ``agent-invoice``, and
   ``summarizing`` in ``suggest`` sums up each invoice after it,
2. ``handover`` in ``full`` does not start under a user without the right
   ``share_attachment``,
3. under one with it, it hands each invoice summed up to the small agent,
   with the result of ``summarizing``, the text and the attachments, by
   a rule that leaves the result of ``bookkeeping`` out: only the one
   whose sender check passed goes, the others are recorded only. What
   arrived is held against the state: the summary and not the categories,
   the text of the mail, a link fetched once and not twice, the keyword
   ``agent-handed-over``,
4. a pass again hands nothing on twice,
5. a link made beside it holds its lifetime and not beyond,
6. measured and said: what the gateway answers for an agent that refuses
   and for one that is away, and how many lines of the gateway's log
   hold a marker of the invented mail.

Each check says ok or FAILED, and the exit code is 1 if one failed.
Never point it at an account that is not a test account.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from agents_common import (  # beside this script
    DAYS,
    ENV,
    LIVE,
    Skip,
    Snapshot,
    connect_mailbox,
    inbox_snapshot,
    live_settings,
    open_gateway,
    profiled,
    put_back,
    run_checks,
    snapshot,
    worker,
)
from agents_common.administration import admin_token
from agents_common.gateway import entry, gateway_lines, keys, master, request
from agents_common.receiver import Receiver
from pydantic import SecretStr

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.handover.agent import Handover
from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.contract import chain_problems
from benethos_mailbox_agents.errors import GatewayUnavailableError, SendGrantError
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.peers import Server
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.handovers import Handing, message_id
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import Files, Results, Store
from benethos_mailbox_client import ApiError, Grant, SyncMailboxClient

PORT, AWAY_PORT = 38471, 38472
# The invoice whose sender check passes, with a PDF, and one whose check
# is unknown.
PASSED, UNKNOWN = "inv-cloudhost-1", "inv-telco-1"
# A word of the invented mail that passes, looked for in the gateway's log.
MARKER = "R-2026-1101"
SIGNS = ("agent-invoice", "agent-summarized")
TOKEN_NAME = "live handover"
READING = ("mail.read", "update_message")
# How long the measure of a refusal and of an agent away waits.
WAIT = 60


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    host: str
    folder: Path
    stack: ExitStack
    upstreams: AsyncExitStack
    receiver: Receiver
    gateway: httpx.AsyncClient
    master: dict[str, str]
    started: float = field(default_factory=time.time)
    admin: SyncMailboxClient | None = None
    admin_token: tuple[str, str] | None = None
    users: dict[str, tuple[str, str]] = field(default_factory=dict)
    entered: dict[str, str] = field(default_factory=dict)
    before: Snapshot = field(default_factory=dict)
    refs: dict[str, MessageRef] = field(default_factory=dict)
    workers: dict[str, Worker] = field(default_factory=dict)
    put_back_done: bool = False

    def account(self) -> str:
        return self.settings.accounts[0]

    def keywords(self) -> tuple[str, ...]:
        found: set[str] = set()
        for one in self.workers.values():
            found |= one.agent.keywords()
        return tuple(sorted(found | set(SIGNS) | {"agent-handed-over"}))

    async def settle(self, *names: str, rounds: int = 3) -> None:
        """Passes of ``names`` until a round of all of them stands still:
        the feed names a change some seconds later."""
        for _ in range(20):
            now = await snapshot(self.mailbox, self.before)
            for name in names:
                await self.workers[name].run_pass()
            if await snapshot(self.mailbox, self.before) == now:
                rounds -= 1
                if not rounds:
                    return
            await asyncio.sleep(6)

    def classifier(self, name: str, stage: str) -> Any:
        values: dict[str, Any] = {"stage": stage, "data_dir": self.folder}
        if name == "summarizing":
            return Summarizing(
                self.settings.model_copy(
                    update={**values, "summarizing_keywords": ["agent-invoice"]}
                )
            )
        listed = LIVE / "chain" / "categorization.bookkeeping.example.json"
        update = {**values, "instance": "bookkeeping", "categorization_file": listed}
        return Categorization(self.settings.model_copy(update=update))

    async def handover(self, user: str) -> Worker:
        """``handover`` in ``full`` under ``user``, with its list, its own
        mailbox and state, the results read from the states beside it."""
        listed = self.folder / "handover.json"
        rule = {
            "keywords": list(SIGNS),
            "to": self.entered["accepting"],
            # The summary goes, the categories of bookkeeping do not,
            # though its keyword is among those of the rule.
            "results": ["summarizing"],
            "include": ["text", "attachments"],
        }
        listed.write_text(json.dumps({"rules": [rule]}), encoding="utf-8")
        found = self.settings.model_copy(
            update={
                "stage": "full",
                "handover_file": listed,
                "data_dir": self.folder,
                "service_token": SecretStr(self.users[user][1]),
                "service_token_file": None,
                "max_attempts": 3,
            }
        )
        agent = Handover(found)
        agent.prepare()
        own = await self.upstreams.enter_async_context(connect_mailbox(found))
        gateway = await self.upstreams.enter_async_context(open_gateway(found))
        state = self.stack.enter_context(
            Store.open(self.folder / f"handover-{user}.db")
        )
        handing = Handing(gateway, Results([Files(self.folder)]), found.max_attempts)
        return Worker(
            agent=agent,
            store=state,
            mailbox=own,
            gateway=gateway,
            now=lambda: datetime.now(UTC),
            handing=handing,
        )


def rule_target(live: Live) -> str:
    """The id of the small agent at the gateway, the target of the rule."""
    return live.entered["accepting"]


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
    for name, allow in (("without", READING), ("with", (*READING, "mail.share"))):
        made = live.admin.create_user(
            f"live handover {name}", grants=[Grant((live.account(),), allow)]
        )
        token = live.admin.create_token(made.id, "live").secret.get_secret_value()
        live.users[name] = (made.id, token)
    for name, port in (("accepting", PORT), ("away", AWAY_PORT)):
        entered = entry(
            f"mailbox-agents-live-{name}",
            f"http://{live.host}:{port}/",
            live.receiver.token,
        )
        created = await live.gateway.post(
            "/v1/agents", headers=live.master, json=entered
        )
        created.raise_for_status()
        live.entered[name] = str(created.json()["agent_id"])
    return "two users, with and without share_attachment, two agents entered"


async def before(live: Live) -> str:
    live.before = await inbox_snapshot(live.mailbox, live.settings)
    for ref in live.before:
        message = await live.mailbox.message(ref)
        local = (message.message_id_header or "").strip("<>").split("@")[0]
        if local in (PASSED, UNKNOWN):
            live.refs[local] = ref
    if set(live.refs) != {PASSED, UNKNOWN}:
        raise AssertionError(f"found {sorted(live.refs)} of the two invoices")
    return f"{len(live.before)} messages in the inbox, both invoices among them"


async def classified(live: Live) -> str:
    for name in ("bookkeeping", "summarizing"):
        agent = live.classifier(name, "suggest")
        agent.prepare()
        gateway = await live.upstreams.enter_async_context(open_gateway(agent.settings))
        state = live.stack.enter_context(Store.open(live.folder / f"{name}.db"))
        profiled(state, agent, gateway.model)
        live.workers[name] = worker(agent, state, live.mailbox, gateway)
        await live.workers[name].backfill(DAYS)
        await live.workers[name].drain()
        await live.settle(name)
    now = await snapshot(live.mailbox, live.refs.values())
    for local, ref in live.refs.items():
        if not set(SIGNS) <= set(now[ref][1]):
            raise AssertionError(f"{local} lacks {SIGNS}")
    summed = sum("agent-summarized" in k for _, k in now.values())
    return f"both invoices carry {' and '.join(SIGNS)}, {summed} summed up"


async def without_right(live: Live) -> str:
    handing = await live.handover("without")
    try:
        await handing.backfill(DAYS)
    except SendGrantError as exc:
        if "share_attachment" not in str(exc):
            raise AssertionError(f"refused for another reason: {exc}") from None
        return "refused with exit code 2, naming share_attachment"
    raise AssertionError("handover started without share_attachment")


async def handed(live: Live) -> str:
    live.workers["handover"] = await live.handover("with")
    found = chain_problems({w.agent.label: w.agent for w in live.workers.values()})
    if found.circles:
        raise AssertionError(f"check names a circle: {found.circles}")
    await live.workers["handover"].backfill(DAYS)
    await live.workers["handover"].drain()
    [came] = live.receiver.received
    data = came.data()
    if data.get("message_id") != live.refs[PASSED].message_id:
        raise AssertionError("another message arrived than the one that passed")
    told = {r["agent"]: r for r in data.get("results", [])}
    if "label" not in told.get("summarizing", {}):
        raise AssertionError(f"the summary is missing: {sorted(told)}")
    if "categorization/bookkeeping" in told:
        raise AssertionError("the result of bookkeeping arrived, not named")
    if not any(MARKER in text for text in came.texts()):
        raise AssertionError("the text of the mail did not arrive")
    [file] = came.fetched
    if file.status != 200 or not file.size or file.again < 400:
        raise AssertionError(f"the link gave {file.status}, then {file.again}")
    now = await snapshot(live.mailbox, live.refs.values())
    if "agent-handed-over" not in now[live.refs[PASSED]][1]:
        raise AssertionError("the invoice that passed lacks agent-handed-over")
    rows = live.workers["handover"].store.actions(live.refs[UNKNOWN])
    if any(r.executed for r in rows if r.action == "hand_over"):
        raise AssertionError("the invoice of an unknown sender was handed on")
    key = message_id(
        live.workers["handover"].agent, live.refs[PASSED], rule_target(live)
    )
    same = "the same" if came.message_id == key else "another"
    return (
        f"no circle, {len(found.notes)} notes, "
        f"one message under {came.method} with {len(came.parts)} parts and "
        f"{same} message id, the summary and not the categories, the text, "
        "a link fetched "
        f"{file.status} then {file.again} ({file.size} bytes from {file.host})"
    )


async def again(live: Live) -> str:
    await live.settle("handover", rounds=2)
    if len(live.receiver.received) != 1:
        raise AssertionError("a message was handed on twice")
    return "nothing handed on twice"


async def lifetime(live: Live) -> str:
    """A link made beside the hand-over: fetched after its lifetime it
    is refused."""
    async with connect_mailbox(
        live.settings.model_copy(
            update={
                "service_token": SecretStr(live.users["with"][1]),
                "service_token_file": None,
            }
        )
    ) as own:
        message = await own.message(live.refs[PASSED])
        link = await own.share(live.refs[PASSED], message.attachments[0].id)
        held = (link.expires_at - datetime.now(UTC)).total_seconds()
        await asyncio.sleep(held + 5)
        async with httpx.AsyncClient(timeout=30) as client:
            late = (await client.get(link.url)).status_code
    if late < 400:
        raise AssertionError(f"fetched {late} after its lifetime")
    return f"named {round(held)} seconds, fetched after them {late}"


async def answers(live: Live) -> str:
    """What the gateway answers for an agent that refuses and for one that
    is away, and how the agents count each: measured, never accepted."""
    short = live.settings.model_copy(update={"gateway_timeout_seconds": WAIT})
    gateway: Gateway = await live.upstreams.enter_async_context(open_gateway(short))
    parts = [{"data": {"account_id": "acc", "message_id": "m"}}]
    key = {"Authorization": f"Bearer {live.settings.secret('gateway_key')}"}
    said = []
    for name in ("accepting", "away"):
        live.receiver.refuse = name == "accepting"
        target = live.entered[name]
        try:
            raw = await live.gateway.post(
                f"/a2a/{target}",
                json=request(f"agents-live-raw-{name}", parts),
                headers={**key, "A2A-Version": "1.0"},
                timeout=WAIT,
            )
        except httpx.TimeoutException:
            came = f"nothing in {WAIT} seconds"
        else:
            came = f"{raw.status_code} {keys(raw)}"
        try:
            handed = await gateway.hand_over(target, f"agents-live-{name}", parts)
        except GatewayUnavailableError:
            counted = "no answer"
        else:
            if handed.accepted:
                raise AssertionError(f"the {name} entry counted as accepting")
            counted = f"refused {handed.refused}"
        what = "a refusal" if name == "accepting" else "an agent away"
        said.append(f"{what}: {came}, counted as {counted}")
    live.receiver.refuse = False
    if not live.receiver.refused_calls:
        raise AssertionError("the refusing agent was never asked")
    return "; ".join(said)


async def gateway_log(live: Live) -> str:
    """How many lines of the gateway's log since the start hold the marker."""
    try:
        lines = gateway_lines(live.started)
    except OSError as exc:
        raise Skip(f"the log is not read here ({type(exc).__name__})") from None
    marked = sum(MARKER in line for line in lines)
    return f"{marked} of {len(lines)} lines since the start hold the marker"


def _revoke(live: Live) -> None:
    """Revoke the token of the administrator the check made, once."""
    if live.admin is not None and live.admin_token is not None:
        made, live.admin_token = live.admin_token, None
        live.admin.revoke_token(*made)


async def clean(live: Live) -> str:
    """Put the inbox back, remove the agents entered and the users made,
    each on its own, and revoke the token whatever a removal met."""
    left: list[str] = []
    try:
        moved = await put_back(live.mailbox, live.before, *live.keywords())
        live.put_back_done = True
        for name, agent_id in list(live.entered.items()):
            try:
                gone = await live.gateway.delete(
                    f"/v1/agents/{agent_id}", headers=live.master
                )
                gone.raise_for_status()
            except httpx.HTTPError:
                left.append(f"agent {name}")
        live.entered.clear()
        if live.admin is not None:
            for name, (user_id, _) in list(live.users.items()):
                try:
                    live.admin.delete_user(user_id)
                except ApiError:
                    left.append(f"user {name}")
            live.users.clear()
    finally:
        _revoke(live)
    if left:
        raise AssertionError(f"not removed: {', '.join(left)}")
    after = await snapshot(live.mailbox, live.before)
    if after != live.before:
        raise AssertionError("the inbox is not as it was")
    return f"{moved} moved back, keywords off, users, token and agents gone"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("users and agents of its own", setup),
    ("the inbox before", before),
    ("bookkeeping and summarizing", classified),
    ("without share_attachment", without_right),
    ("handover in full", handed),
    ("again", again),
    ("a link after its lifetime", lifetime),
    ("what the gateway answers", answers),
    ("the gateway's log", gateway_log),
    ("put back", clean),
]


async def run(settings: Settings, host: str) -> int:
    receiver = Receiver(secrets.token_urlsafe(32), f"http://{host}:{PORT}/")
    base = (settings.gateway_url or "").removesuffix("/v1")
    async with AsyncExitStack() as upstreams:
        mailbox = await upstreams.enter_async_context(connect_mailbox(settings))
        gateway = await upstreams.enter_async_context(
            httpx.AsyncClient(base_url=base, timeout=180)
        )
        await upstreams.enter_async_context(Server(receiver, host, PORT).serving())
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            live = Live(
                settings,
                mailbox,
                host,
                Path(folder),
                stack,
                upstreams,
                receiver,
                gateway,
                master(),
            )
            try:
                failed = await run_checks(live, CHECKS, stop=True)
            finally:
                if not live.put_back_done and (
                    live.before
                    or live.users
                    or live.entered
                    or live.admin_token is not None
                ):
                    print(f"         {await clean(live)}")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="The live check of handover.")
    parser.add_argument("--env-file", type=Path, default=ENV)
    parser.add_argument("--host", required=True)
    args = parser.parse_args()
    found = live_settings(args.env_file, "handover")
    sys.exit(asyncio.run(run(found, args.host)))
