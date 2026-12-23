"""What the tests of a forward sent share: an agent that sends to one
address, the three actions forwarding asks for, an executor on a wired
world, and a send whose answer was lost or that went out."""

from __future__ import annotations

from typing import ClassVar

import pytest

from benethos_mailbox_agents.contract import Action, ActionRequest, Limits
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.runtime.actions import Executor
from benethos_mailbox_agents.runtime.metrics import Metrics

from ..agents_helpers import Wired, settings
from .actions_helpers import REF, Every

TO = ("books@example.org",)


class Sender(Every):
    limits: ClassVar[Limits] = Limits(drafts_per_day=20)

    def recipients(self) -> frozenset[str]:
        return frozenset({"books@example.org", "desk@example.org"})

    def sends_to(self) -> frozenset[str]:
        return frozenset({"books@example.org"})


def requests(*to: str, held: bool = False) -> list[ActionRequest]:
    """What forwarding asks for a rule that sends: the draft, its send and
    the keyword that says it went out."""
    addresses = to or TO
    return [
        ActionRequest(
            Action.DRAFT_FORWARD,
            REF,
            recipients=addresses,
            forward_as="inline",
            why="send",
            held=held,
        ),
        ActionRequest(
            Action.SEND_FORWARD,
            REF,
            recipients=addresses,
            forward_as="inline",
            why="send",
            held=held,
        ),
        ActionRequest(Action.ADD_KEYWORD, REF, keyword="echo", why="send", held=held),
    ]


def me_asked(world: Wired) -> int:
    """How often the rights were asked for."""
    return sum(1 for r in world.service.requests if r.url.path == "/v1/me")


def executor(world: Wired, stage: str = "full") -> Executor:
    return Executor(
        agent=Sender(settings(stage=stage)),
        store=world.store,
        mailbox=world.mailbox,
        now=world.clock,
    )


def jobs(world: Wired) -> list[dict[str, object]]:
    return list(world.service.outbox.jobs.values())


def keyword_set(world: Wired) -> bool:
    return any(
        "echo" in body.get("add_keywords", []) for _, body in world.service.writes()
    )


async def lost(world: Wired, monkeypatch: pytest.MonkeyPatch) -> Executor:
    """A send whose answer and its check did not come: queued in the
    outbox, recorded and not taken."""
    mailbox = world.mailbox
    real = mailbox.send_draft

    async def lost(*args: object, **kwargs: object) -> str:
        await real(*args, **kwargs)  # type: ignore[arg-type]
        raise MailboxUnavailableError("the answer did not come")

    monkeypatch.setattr(mailbox, "send_draft", lost)
    run = executor(world)
    with pytest.raises(MailboxUnavailableError):
        await run(requests())
    monkeypatch.undo()
    send = [
        r
        for r in world.store.actions(REF)
        if r.action == "send_forward" and r.stage == "full"
    ]
    assert [r.executed for r in send] == [False]
    return run


async def sent(world: Wired) -> tuple[Executor, str]:
    """A forward sent in full: its job, still queued."""
    run = executor(world)
    await run(requests())
    [job] = jobs(world)
    return run, str(job["id"])


def metric(metrics: Metrics, outcome: str) -> float:
    found = metrics.registry.get_sample_value(
        "mailbox_agents_sends_total", {"outcome": outcome}
    )
    return float(found or 0)
