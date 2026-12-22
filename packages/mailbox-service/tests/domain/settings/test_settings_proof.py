"""Every step of the page Settings asks for its right and for the proof:
the import, the app of a provider set, removed and taken, one setting
taken and the save. Refused, nothing is written and the source stays."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.settings import Edits, SecretProbe
from benethos_mailbox_service.errors import BadRequestError, ForbiddenError

from ...conftest import CHEAP
from ..factor_helpers import (
    SECRET,
    Clock,
    access_of,
    anna,
    credentials,
    now_code,
    with_factor,
)

Step = Callable[[Services, Access, Proof], Awaitable[object]]


def _import(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.import_settings(access, proof, overwrite=True)


def _take(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.take(access, "audit_days", proof)


def _set_app(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.set_app(access, "google", "c-2", "secret-2", None, proof)


def _remove_app(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.remove_app(access, "google", proof)


def _take_app(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.take_app(access, "google", proof)


def _save(services: Services, access: Access, proof: Proof) -> Awaitable[object]:
    return services.settings.save(access, Edits({"link_seconds": "60"}), proof)


STEPS: dict[str, Step] = {
    "import": _import,
    "take": _take,
    "set app": _set_app,
    "remove app": _remove_app,
    "take app": _take_app,
    "save": _save,
}


@pytest.fixture
def held(master_key: None, factor_clock: Clock) -> Iterator[Services]:
    """A service whose configuration names other values than it applies."""
    built = build_services(
        Settings(
            storage="memory",
            audit_days=30,
            oauth_google_client_id="c-1",
            oauth_google_client_secret=SecretStr("secret-1"),
        ),
        password_hasher=CHEAP,
        clock=factor_clock,
    )
    built.vault.initialize()
    live = built.settings.live
    live.take_once()
    live.set("audit_days", 60, HOST)
    live.set_app(
        "google",
        {
            "oauth_google_client_id": "c-0",
            "oauth_google_client_secret": SecretStr("secret-0"),
        },
        HOST,
    )
    yield built
    built.close()


def _may(services: Services, user: User, *operations: str) -> Access:
    """``user`` with these rights of the service."""
    stored = services.repositories.users.get(user.id)
    services.repositories.users.save(
        stored.model_copy(update={"service": list(operations)})
    )
    return access_of(services, user)


@pytest.mark.parametrize("name", STEPS)
async def test_a_wrong_password_changes_nothing_and_counts(
    held: Services, name: str
) -> None:
    access = _may(held, await anna(held), "get_settings", "change_settings")
    before = held.repositories.settings.state()
    for count, password in enumerate(("", "not the password"), 1):
        with pytest.raises(BadRequestError, match="password is not right"):
            await STEPS[name](held, access, Proof(password))
        assert len(credentials(held, "auth.confirm_failed")) == count
    assert held.repositories.settings.state() == before
    # With the right one the step goes through: nothing else refused it.
    await STEPS[name](held, access, Proof(SECRET))
    assert held.repositories.settings.state() != before


@pytest.mark.parametrize("name", STEPS)
async def test_a_second_factor_is_asked_as_well(
    held: Services, factor_clock: Clock, name: str
) -> None:
    user, secret, _ = await with_factor(held, factor_clock)
    access = _may(held, user, "get_settings", "change_settings")
    before = held.repositories.settings.state()
    with pytest.raises(BadRequestError, match="code is not right"):
        await STEPS[name](held, access, Proof(SECRET))
    assert held.repositories.settings.state() == before
    await STEPS[name](held, access, Proof(SECRET, now_code(secret, factor_clock)))
    assert held.repositories.settings.state() != before


@pytest.mark.parametrize("name", STEPS)
async def test_a_right_taken_during_the_proof_changes_nothing(
    held: Services, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """The hash of the password takes most of a second."""
    user = await anna(held)
    access = _may(held, user, "get_settings", "change_settings")
    before = held.repositories.settings.state()
    reconfirm = held.auth.reconfirm

    async def slow(access: Access, proof: Proof) -> None:
        await reconfirm(access, proof)
        _may(held, user, "get_settings")

    monkeypatch.setattr(held.auth, "reconfirm", slow)
    with pytest.raises(ForbiddenError, match="change_settings"):
        await STEPS[name](held, access, Proof(SECRET))
    assert held.repositories.settings.state() == before


async def test_a_right_taken_while_the_provider_is_asked_changes_nothing(
    held: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await anna(held)
    access = _may(held, user, "get_settings", "change_settings")
    before = held.repositories.settings.state()

    async def tried(*_: object) -> str:
        _may(held, user, "get_settings")
        return "tried"

    monkeypatch.setattr(SecretProbe, "tried", tried)
    with pytest.raises(ForbiddenError, match="change_settings"):
        await _set_app(held, access, Proof(SECRET))
    assert held.repositories.settings.state() == before


@pytest.mark.parametrize("name", STEPS)
async def test_who_may_only_read_the_settings_changes_none(
    held: Services, name: str
) -> None:
    """With the right password: the right alone refuses."""
    access = _may(held, await anna(held), "get_settings")
    before = held.repositories.settings.state()
    with pytest.raises(ForbiddenError, match="change_settings"):
        await STEPS[name](held, access, Proof(SECRET))
    assert held.repositories.settings.state() == before
