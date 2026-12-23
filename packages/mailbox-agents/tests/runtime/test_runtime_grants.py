"""The right to link attachments, checked for an agent whose rule hands
them on: before a pass and a backfill in ``full``, and said by
``status``. Never asked of an agent that hands no attachments on."""

from __future__ import annotations

import pytest

from benethos_mailbox_agents.contract import HandOverRule
from benethos_mailbox_agents.errors import SendGrantError
from benethos_mailbox_agents.runtime import grants

from ..agents_fake import ACCOUNT
from ..agents_helpers import Wired, settings
from .actions_helpers import Every

SIGN = "agent-invoice"


class Linking(Every):
    def hands_over(self) -> tuple[HandOverRule, ...]:
        return (HandOverRule((SIGN,), "reader", (), ("text", "attachments")),)


class Checking(Every):
    def checks_senders(self) -> bool:
        return True


class Telling(Every):
    def hands_over(self) -> tuple[HandOverRule, ...]:
        return (HandOverRule((SIGN,), "reader", (), ("text",)),)


def me_asked(world: Wired) -> int:
    return sum(1 for r in world.service.requests if r.url.path == "/v1/me")


async def test_the_right_lets_it_start(actions_world: Wired) -> None:
    actions_world.service.me_accounts[ACCOUNT] = {"operations": ["share_attachment"]}

    await grants.ensure(Linking(settings(stage="full")), actions_world.mailbox, set())


async def test_without_the_right_it_does_not_start(actions_world: Wired) -> None:
    actions_world.service.me_accounts[ACCOUNT] = {"operations": ["update_message"]}

    linking = Linking(settings(stage="full"))
    with pytest.raises(SendGrantError) as raised:
        await grants.ensure(linking, actions_world.mailbox, set())

    assert str(raised.value) == (
        f"{linking.label} may not hand on the attachments of acc1: "
        "the user lacks share_attachment"
    )


async def test_an_account_not_granted_now_is_not_judged(actions_world: Wired) -> None:
    """A right that lacks on an account granted ends the agent. One not
    granted at all is away, and the loop goes on with the others."""
    named = settings(stage="full", accounts=[ACCOUNT, "gone"])
    actions_world.service.me_accounts[ACCOUNT] = {"operations": ["share_attachment"]}

    await grants.ensure(Linking(named), actions_world.mailbox, set())


@pytest.mark.parametrize(
    ("agent", "stage"),
    [(Linking, "suggest"), (Telling, "full"), (Every, "full")],
)
async def test_nothing_is_asked_where_no_link_is_made(
    actions_world: Wired, agent: type[Every], stage: str
) -> None:
    await grants.ensure(agent(settings(stage=stage)), actions_world.mailbox, set())

    assert me_asked(actions_world) == 0


async def test_status_says_per_account_whether_it_may(actions_world: Wired) -> None:
    linking = Linking(settings())

    assert await grants.lines(linking, actions_world.mailbox) == [
        "attachments of acc1: not handed on, the user lacks share_attachment"
    ]
    actions_world.service.me_accounts[ACCOUNT] = {"operations": ["share_attachment"]}
    assert await grants.lines(linking, actions_world.mailbox) == [
        "attachments of acc1: may be handed on"
    ]
    assert await grants.lines(Telling(settings()), actions_world.mailbox) == []


async def test_status_names_an_account_that_checks_no_sender(
    actions_world: Wired,
) -> None:
    checking = Checking(settings())
    actions_world.service.me_accounts[ACCOUNT] = {"capabilities": ["keywords"]}

    assert await grants.lines(checking, actions_world.mailbox) == [
        "sender check in acc1: none, what waits for a passed check is recorded "
        "only: set its authserv_id in the mailbox service"
    ]
    actions_world.service.me_accounts[ACCOUNT] = {
        "capabilities": ["keywords", "sender_check"]
    }
    assert await grants.lines(checking, actions_world.mailbox) == []
    assert grants.asked(checking) and not grants.asked(Every(settings()))
