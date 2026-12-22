"""Each operation of the API asks for its own right. Once with a token that
holds every other right, of the service and on the account, so that only
the one missing can refuse, and once over every operation of the document
with a token that holds none. A new operation needs its line here."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any, NoReturn

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.models import Folder, Grant, Message, ProviderType
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.domain.discovery import DiscoveryService
from benethos_mailbox_service.domain.rights import Access, permissions
from benethos_mailbox_service.domain.settings import Edits
from benethos_mailbox_service.domain.webhooks.service import WebhookCreate
from benethos_mailbox_service.errors import ForbiddenError

from ...conftest import ADMIN, CHEAP, bearer_for, create_account, memory_of

pytestmark = pytest.mark.usefixtures("master_key")

MCP = "https://mcp.example.org/mcp"
HOOK = {"url": "https://hooks.example.org/mail"}
GRANT = {"accounts": ["*"], "allow": ["mail.read"]}

# A body the document takes, for each operation that has one, so nothing
# but the right can refuse it.
BODIES: dict[str, Any] = {
    "batch_messages": {"ids": ["m1"], "action": "delete"},
    "create_account": {"provider": "memory", "email": "new@example.org"},
    "create_draft": {"subject": "A draft"},
    "create_folder": {"name": "Projects"},
    "create_role": {"id": "made", "grants": [GRANT]},
    "create_token": {"name": "made"},
    "create_user": {"name": "made"},
    "create_webhook": HOOK,
    "discover_account": {"email": "someone@example.org"},
    "get_message_summaries": {"ids": ["m1"]},
    "replace_role": {"grants": [GRANT]},
    "send_draft": {},
    "send_message": {"to": [{"email": "boss@example.org"}], "text": "Hello"},
    "set_password": {"password": "a long passphrase for this"},
    "share_attachment": {},
    "start_device_oauth": {},
    "update_account": {"display_name": "Renamed"},
    "update_draft": {"subject": "Changed"},
    "update_folder": {"name": "Renamed"},
    "update_message": {"seen": True},
    "update_user": {"description": "Changed"},
    "update_webhook": {"url": "https://elsewhere.example.org/"},
}

# What a query must name.
QUERIES = {"list_threads": {"folder": "inbox"}}

# Rights of the service with no route of the API: the pages alone use them.
PAGES_ALONE: dict[str, Callable[[Services, Access], object]] = {
    "change_settings": lambda services, access: services.settings.review(
        access, Edits()
    ),
    "read_service_log": lambda services, access: services.log.lines(access, limit=1),
    "show_recovery_key": lambda services, access: asyncio.run(
        services.recovery.show(access, "")
    ),
    "set_own_attach_urls": lambda services, access: asyncio.run(
        services.attach_urls.set_own(access, [], Proof())
    ),
}

# What a token without any right is answered, by operation, where it is no
# refusal of the right: open to every caller, a list of what the caller may
# see, which is empty then, and a step only who began it can go on with.
OPEN = {"health", "get_health", "get_me", "list_permissions"}
EMPTY = {"list_accounts", "list_all_messages", "list_all_changes", "list_all_sends"}
BEGUN_BY_THE_CALLER = {"poll_device_oauth"}
# The sign-in of an account asks for the right to what it ends in, and its
# polls for nothing more than having begun it (PERMISSIONS.md). A job of
# the outbox is found by who may list it.
ASKED_AS = {
    "start_device_oauth": "create_account",
    "get_outbox_job": "list_outbox",
    "cancel_send": "list_outbox",
}
# The outbox of an account opens to who may read its sends or manage it as
# well (PERMISSIONS.md).
_OUTBOX = frozenset({"list_sends", "update_account"})
OPENED_AS_WELL = {
    "list_outbox": _OUTBOX,
    "get_outbox_job": _OUTBOX,
    "cancel_send": _OUTBOX,
}


def _no_lookup(*_: object) -> NoReturn:
    raise AssertionError("a name was looked up")


class World:
    """A service with a record for each id a path of the API names."""

    def __init__(self, messages: list[Message]) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("Claude", ("https://claude.example/back",), "app1")
        settings = Settings(
            storage="memory",
            sync_interval=0,
            rate_limit_per_minute=0,
            rate_limit_anonymous_per_minute=0,
            sign_in_failures=10_000,
            connect_resources=[MCP],
            connect_second_factor=False,
        )
        self.services = build_services(
            settings,
            provider_factory=lambda *_, **__: MemoryProvider(messages=messages),
            password_hasher=CHEAP,
            authorization=self.server,
            # Nothing here may reach a provider or a name server: the
            # clients of the service would.
            oauth_clients={},
            discovery=DiscoveryService([], _no_lookup, _no_lookup),
            resolve=_no_lookup,
            lookup=_no_lookup,
        )
        self.services.vault.initialize()
        account = create_account(
            self.services.accounts, ProviderType.MEMORY, "me@example.com"
        )
        memory_of(self.services, account.id).folders.append(
            Folder(id="archive", name="Archive")
        )
        role = self.services.roles.create_role(ADMIN, "empty", [])
        user = self.services.users.create_user(ADMIN, "other", [], [], ui_sign_in=True)
        token = self.services.auth.issue_token(user.id, "laptop").token
        self.ids = {
            "account_id": account.id,
            "message_id": "m1",
            "thread_id": "m1",
            "folder_id": "archive",
            "draft_id": "d1",
            "attachment_id": "a1",
            "job_id": "j1",
            "role_id": role.id,
            "user_id": user.id,
            "token_id": token.id,
            "webhook_id": self.services.webhooks.create_webhook(
                ADMIN, WebhookCreate(**HOOK)
            ).id,
            "provider": "microsoft",
            "sign_in_id": "s1",
            "app_id": "app1",
            "passkey_id": "p1",
            "device_id": "d1",
            "secret": "none",
        }
        self.client = TestClient(create_app(settings, self.services))
        document = self.client.app.openapi()  # type: ignore[attr-defined]
        self.operations: dict[str, tuple[str, str]] = {
            operation["operationId"]: (method.upper(), path)
            for path, item in document["paths"].items()
            for method, operation in item.items()
        }

    def ask(self, operation: str, bearer: dict[str, str]) -> tuple[int, str]:
        """The status and the message of ``operation``, for ``bearer``."""
        method, path = self.operations[operation]
        url = path
        for name, value in self.ids.items():
            url = url.replace(f"{{{name}}}", value)
        assert "{" not in url, f"no record for {path}"
        answer = self.client.request(
            method,
            url,
            json=BODIES.get(operation),
            params=QUERIES.get(operation),
            headers=bearer,
        )
        refused = answer.status_code in (400, 403, 404)
        said = answer.json()["error"]["message"] if refused else answer.text
        return answer.status_code, said

    def but(self, operation: str) -> tuple[Access, dict[str, str]]:
        """A caller with every right of the service that can be given but
        ``operation``, and a webhook of its own."""
        givable = permissions.SERVICE - permissions.ADMIN_ONLY
        rights = sorted(givable - {operation})
        bearer = bearer_for(self.services, service=rights)
        user = self.services.repositories.users.list()[-1]
        access = self.services.auth.access_of(user.id)
        assert access is not None
        owner = Access(user.id, "owner", [], service=["admin"])
        hook = self.services.webhooks.create_webhook(owner, WebhookCreate(**HOOK))
        self.ids["webhook_id"] = hook.id
        return access, bearer


@pytest.fixture
def world(messages: list[Message]) -> Iterator[World]:
    built = World(messages)
    yield built
    built.services.close()


def test_every_right_of_the_service_is_asked_for_by_its_own_name(world: World) -> None:
    wrong: list[str] = []
    for operation in sorted(permissions.SERVICE - BEGUN_BY_THE_CALLER):
        asked = ASKED_AS.get(operation, operation)
        access, bearer = world.but(asked)
        if operation in PAGES_ALONE:
            with pytest.raises(ForbiddenError) as refused:
                PAGES_ALONE[operation](world.services, access)
            status, message = 403, str(refused.value)
        else:
            assert operation in world.operations, f"no line for {operation}"
            status, message = world.ask(operation, bearer)
        if (status, message) != (403, f"missing right: {asked}"):
            wrong.append(f"{operation}: {status} {message}")
    assert wrong == []


def test_no_operation_answers_a_token_without_rights(world: World) -> None:
    listed: dict[str, str] = {}
    wrong: list[str] = []
    for operation in sorted(world.operations):
        status, message = world.ask(operation, bearer_for(world.services))
        if operation in OPEN:
            expected = status == 200
        elif operation in EMPTY:
            listed[operation] = message
            expected = status == 200
        elif operation in BEGUN_BY_THE_CALLER:
            expected = status == 400
        else:
            expected = status in (403, 404)
        if not expected:
            wrong.append(f"{operation}: {status} {message[:200]}")
    assert wrong == [], "\n".join(wrong)
    for operation, answer in listed.items():
        found = json.loads(answer)
        lists = [found] if isinstance(found, list) else found.values()
        assert not any(each for each in lists if isinstance(each, list)), operation


def test_every_right_on_an_account_is_asked_for_by_its_own_name(
    world: World,
) -> None:
    """A token with every other right on this account, which sees it."""
    account = world.ids["account_id"]
    wrong: list[str] = []
    for operation, (_, path) in sorted(world.operations.items()):
        if "{account_id}" not in path:
            continue
        asked = ASKED_AS.get(operation, operation)
        kept = permissions.ON_AN_ACCOUNT - {asked}
        kept -= OPENED_AS_WELL.get(operation, frozenset())
        grant = Grant(accounts=[account], allow=sorted(kept))
        status, message = world.ask(operation, bearer_for(world.services, grant))
        expected = (403, f"missing right: {asked} on account {account}")
        if (status, message) != expected:
            wrong.append(f"{operation}: {status} {message[:200]}")
    assert wrong == []


def test_a_grant_on_another_account_opens_none(world: World) -> None:
    """Every right on an account, but not on this one."""
    other = create_account(
        world.services.accounts, ProviderType.MEMORY, "other@example.com"
    )
    groups = [g for g in permissions.GROUPS if not permissions.is_service(g)]
    bearer = bearer_for(world.services, Grant(accounts=[other.id], allow=groups))
    wrong = []
    for operation, (_, path) in sorted(world.operations.items()):
        if "{account_id}" in path:
            status, message = world.ask(operation, bearer)
            if status not in (403, 404):
                wrong.append(f"{operation}: {status} {message[:200]}")
    assert wrong == []
