"""What the tests of accounts share: a second account, its provider that
does not answer, and an agent that waits for its mail."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import unquote

import httpx

from benethos_mailbox_agents.contract import Route, Trigger
from benethos_mailbox_agents.records import Event, MailMessage, MessageRef

from ..agents_fake import wire_message
from ..agents_helpers import Echo, Wired

OTHER = "acc2"


def ref(message_id: str, account_id: str = OTHER) -> MessageRef:
    return MessageRef(account_id=account_id, message_id=message_id)


def state(world: Wired, message_id: str, account_id: str = OTHER) -> tuple[str, int]:
    row = world.store.message(ref(message_id, account_id))
    assert row is not None
    return row.state, row.attempts


def fails(*named: str) -> Callable[[httpx.Request], httpx.Response | None]:
    """A 502 of the provider for each path that holds one of ``named``."""

    def instead(request: httpx.Request) -> httpx.Response | None:
        if any(name in unquote(request.url.path) for name in named):
            return httpx.Response(
                502, json={"error": {"code": "provider_error", "message": "x"}}
            )
        return None

    return instead


def arrives(world: Wired, *ids: str, account_id: str = OTHER) -> None:
    for message_id in ids:
        world.service.add(
            wire_message(message_id, subject="Your invoice", account_id=account_id)
        )


def gap(world: Wired) -> None:
    """A mail in each account while the feed was not read, and a feed that
    does not reach back to it."""
    for account_id in ("acc1", OTHER):
        world.service.add(
            wire_message("gap", subject="Your invoice", account_id=account_id), None
        )
    world.service.feed = [{}] * 3
    world.service.expired = {"0"}


def down(world: Wired) -> Callable[[httpx.Request], httpx.Response | None]:
    """The provider of the other account is down: a list across accounts
    that asks it as well names it as incomplete."""
    refused = fails("/accounts/acc2/")

    def instead(request: httpx.Request) -> httpx.Response | None:
        asked = request.url.params.get_list("accounts")
        if request.url.path != "/v1/messages" or (asked and OTHER not in asked):
            return refused(request)
        page = world.service.listed(request)
        page["items"] = [i for i in page["items"] if i["account_id"] != OTHER]
        named = {"account_id": OTHER, "code": "provider_error", "message": "x"}
        return httpx.Response(200, json={**page, "incomplete": [named]})

    return instead


class Waits(Echo):
    """Decides mail that carries a keyword, and observes the rest."""

    triggers = Trigger(routes={"message.created": Route.OBSERVE})

    def select(self, event: Event) -> Route | None:
        return self.triggers.routes.get(event.type)

    def decide_again(self, message: MailMessage) -> bool:
        return True
