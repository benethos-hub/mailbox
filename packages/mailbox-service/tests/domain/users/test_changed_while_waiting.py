"""A hash of a password takes most of a second. What someone else changes
in that time stays: no record read before the wait is saved after it, and
a sign-in or a change goes by the password there is at its end."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.secrets import PasswordHasher, Scrypt
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    SignInOverError,
    UnauthorizedError,
)

from ...conftest import ADMIN
from ...passkey_fake import Authenticator
from ..factor_helpers import (
    SECRET,
    SOURCE,
    Clock,
    access_of,
    add_device,
    add_passkey,
    anna,
    credentials,
    device_id,
    now_code,
    with_factor,
)

OTHER = "another passphrase for anna"
URL = "https://files.example.org/a/"


class Waiting:
    """What happens while a hash runs, once: the service's own way to run
    one, followed by the change of someone else."""

    def __init__(self, services: Services) -> None:
        passwords: Any = services.auth.passwords
        self._run = passwords._run
        self._meanwhile: Callable[[], object] | None = None
        self._after = 0
        passwords._run = self._hashed

    def then(self, meanwhile: Callable[[], object], *, after: int = 1) -> None:
        """``meanwhile`` at the end of the hash of this number."""
        self._meanwhile, self._after = meanwhile, after

    async def _hashed(self, function: Any, *args: Any) -> Any:
        done = await self._run(function, *args)
        self._after -= 1
        if self._meanwhile is not None and self._after == 0:
            meanwhile, self._meanwhile = self._meanwhile, None
            meanwhile()
        return done


@pytest.fixture
def waiting(factor_services: Services) -> Iterator[Waiting]:
    yield Waiting(factor_services)


def _keep(services: Services, user: User, password: str, *, must_change: bool) -> None:
    """A password set by someone else, at a time of its own."""
    hashed = PasswordHasher(Scrypt(log_n=4, r=1, p=1)).hash(password)
    services.auth.passwords.keep(user.id, hashed, must_change=must_change)


async def _own(services: Services) -> User:
    """Anna, who keeps a list of her own."""
    user = await anna(services)
    return services.users.update_user(ADMIN, user.id, service=["set_own_attach_urls"])


async def test_a_disable_made_during_the_proof_stays(
    factor_services: Services, waiting: Waiting
) -> None:
    user = await _own(factor_services)
    access = access_of(factor_services, user)
    waiting.then(
        lambda: factor_services.users.update_user(
            ADMIN, user.id, disabled=True, service=[]
        )
    )
    with pytest.raises(ForbiddenError, match="changed meanwhile"):
        await factor_services.attach_urls.set_own(access, [URL], Proof(SECRET))
    now = factor_services.users.get_user(ADMIN, user.id)
    assert (now.disabled, now.service, now.attach_urls) == (True, [], [])


async def test_a_right_taken_during_the_proof_counts(
    factor_services: Services, waiting: Waiting
) -> None:
    user = await _own(factor_services)
    access = access_of(factor_services, user)
    waiting.then(lambda: factor_services.users.update_user(ADMIN, user.id, service=[]))
    with pytest.raises(ForbiddenError, match="set_own_attach_urls"):
        await factor_services.attach_urls.set_own(access, [URL], Proof(SECRET))


async def _manager(services: Services) -> User:
    """Anna, an administrator beside another one."""
    user = await anna(services)
    services.users.create_user(
        ADMIN, "admin", [], [], service=["admin"], ui_sign_in=True
    )
    return services.users.update_user(ADMIN, user.id, service=["admin"])


@pytest.mark.parametrize("change", [{"service": []}, {"disabled": True}])
async def test_a_right_taken_during_the_proof_shows_no_recovery_key(
    factor_services: Services, waiting: Waiting, change: dict[str, Any]
) -> None:
    user = await _manager(factor_services)
    access = access_of(factor_services, user)
    waiting.then(lambda: factor_services.users.update_user(ADMIN, user.id, **change))
    with pytest.raises(ForbiddenError):
        await factor_services.recovery.show(access, SECRET)
    assert credentials(factor_services, "system.recovery_shown") == []


async def test_a_factor_removed_during_the_proof_brings_no_new_codes(
    factor_services: Services, factor_clock: Clock, waiting: Waiting
) -> None:
    user, secret, _ = await with_factor(factor_services, factor_clock)
    access = access_of(factor_services, user)
    waiting.then(lambda: factor_services.factors.remove(ADMIN, user.id))
    with pytest.raises(ConflictError, match="no second factor"):
        await factor_services.factors.renew_codes(
            access, SECRET, now_code(secret, factor_clock)
        )
    assert factor_services.factors.mine(access).recovery_codes_left == 0


async def test_a_device_removed_during_the_proof_leaves_the_others(
    factor_services: Services, factor_clock: Clock, waiting: Waiting
) -> None:
    user, _, codes = await with_factor(factor_services, factor_clock)
    for name, code in (("Tablet", codes[0]), ("Watch", codes[1])):
        await add_device(factor_services, user, factor_clock, name, code)
    access = access_of(factor_services, user)
    ids = [device_id(factor_services, user, n) for n in ("Phone", "Tablet", "Watch")]
    waiting.then(lambda: factor_services.totp.remove_device(ADMIN, user.id, ids[1]))
    with pytest.raises(NotFoundError, match="you have no device"):
        await factor_services.totp.remove_own_devices(access, ids, SECRET, codes[2])
    left = [device.name for device in factor_services.factors.mine(access).totp]
    assert sorted(left) == ["Phone", "Watch"]


async def test_a_passkey_removed_during_the_proof_leaves_the_others(
    factor_services: Services, waiting: Waiting
) -> None:
    user = await anna(factor_services)
    codes = await add_passkey(factor_services, user, Authenticator(), "Laptop")
    await add_passkey(factor_services, user, Authenticator(), "Key", codes[0])
    access = access_of(factor_services, user)
    ids = [key.id for key in factor_services.factors.mine(access).passkeys]
    waiting.then(
        lambda: factor_services.passkeys.remove_passkey(ADMIN, user.id, ids[1])
    )
    with pytest.raises(NotFoundError, match="you have no passkey"):
        await factor_services.passkeys.remove_own(access, ids, SECRET, codes[1])
    left = [key.id for key in factor_services.factors.mine(access).passkeys]
    assert left == ids[:1]


async def test_what_changed_during_the_proof_stays_beside_the_list(
    factor_services: Services, waiting: Waiting
) -> None:
    user = await _own(factor_services)
    access = access_of(factor_services, user)
    waiting.then(
        lambda: factor_services.users.update_user(
            ADMIN, user.id, description="From the office", grants=[]
        )
    )
    await factor_services.attach_urls.set_own(access, [URL], Proof(SECRET))
    now = factor_services.users.get_user(ADMIN, user.id)
    assert (now.description, now.grants) == ("From the office", [])
    assert now.attach_urls == [URL]


async def test_a_user_deleted_during_the_proof_is_not_made_again(
    factor_services: Services, waiting: Waiting
) -> None:
    """A list saved by an administrator for a user deleted meanwhile."""
    admin = await anna(factor_services)
    factor_services.users.update_user(ADMIN, admin.id, service=["admin"])
    access = access_of(factor_services, admin)
    other = factor_services.users.create_user(ADMIN, "other", [], [])
    waiting.then(lambda: factor_services.repositories.users.delete(other.id))
    with pytest.raises(NotFoundError):
        await factor_services.attach_urls.set_for(
            access, other.id, [URL], Proof(SECRET)
        )
    with pytest.raises(NotFoundError):
        factor_services.users.get_user(ADMIN, other.id)


@pytest.mark.parametrize("after", [1, 2])
async def test_a_one_time_password_made_meanwhile_is_not_written_over(
    factor_services: Services, factor_clock: Clock, waiting: Waiting, after: int
) -> None:
    """During the check of the current password, and during the hash of
    the new one."""
    user = await anna(factor_services)
    access = access_of(factor_services, user)

    def set_anew() -> None:
        factor_clock.tick(seconds=1)
        _keep(factor_services, user, OTHER, must_change=True)

    waiting.then(set_anew, after=after)
    with pytest.raises((ConflictError, BadRequestError)) as refused:
        await factor_services.passwords.change_password(
            access, SECRET, "a third passphrase for anna"
        )
    assert "password" in str(refused.value)
    stored = factor_services.auth.passwords.stored(user.id)
    assert stored is not None and stored.must_change
    assert await factor_services.auth.passwords.matches(user.id, OTHER)


async def test_a_sign_in_with_the_old_password_gets_no_session(
    factor_services: Services, factor_clock: Clock, waiting: Waiting
) -> None:
    user = await anna(factor_services)

    def changed() -> None:
        factor_clock.tick(seconds=1)
        _keep(factor_services, user, OTHER, must_change=False)

    waiting.then(changed)
    with pytest.raises(UnauthorizedError):
        await factor_services.auth.sign_in("Anna", SECRET, source=SOURCE)
    assert credentials(factor_services, "auth.signed_in") == []
    await factor_services.auth.sign_in("Anna", OTHER, source=SOURCE)


async def test_a_user_disabled_during_the_check_gets_no_session(
    factor_services: Services, waiting: Waiting
) -> None:
    user = await anna(factor_services)
    waiting.then(
        lambda: factor_services.users.update_user(ADMIN, user.id, disabled=True)
    )
    with pytest.raises(UnauthorizedError):
        await factor_services.auth.sign_in("Anna", SECRET, source=SOURCE)


async def test_a_hash_made_anew_writes_over_no_changed_password(
    factor_services: Services,
    factor_clock: Clock,
    waiting: Waiting,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await anna(factor_services)
    passwords: Any = factor_services.auth.passwords
    monkeypatch.setattr(type(passwords._hasher), "needs_rehash", lambda *_: True)

    def changed() -> None:
        factor_clock.tick(seconds=1)
        _keep(factor_services, user, OTHER, must_change=False)

    # The first hash checks, the second makes the hash anew.
    waiting.then(changed, after=2)
    assert not await passwords.matches(user.id, SECRET)
    assert await passwords.matches(user.id, OTHER)
    assert not await passwords.matches(user.id, SECRET)


async def test_a_hash_made_anew_keeps_everything_else(
    factor_services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await anna(factor_services)
    passwords: Any = factor_services.auth.passwords
    before = passwords.stored(user.id)
    monkeypatch.setattr(type(passwords._hasher), "needs_rehash", lambda *_: True)
    assert await passwords.matches(user.id, SECRET)
    after = passwords.stored(user.id)
    assert after.hash != before.hash
    assert (after.updated_at, after.must_change) == (before.updated_at, False)


@pytest.mark.parametrize("change", ["delete", "api only"])
async def test_a_user_gone_during_the_hash_gets_no_password(
    factor_services: Services, waiting: Waiting, change: str
) -> None:
    user = await anna(factor_services)
    admin = factor_services.users.create_user(
        ADMIN, "admin", [], [], service=["admin"], ui_sign_in=True
    )
    access = access_of(factor_services, admin)

    def gone() -> None:
        factor_services.auth.passwords.delete(user.id)
        if change == "delete":
            factor_services.repositories.users.delete(user.id)
        else:
            factor_services.users.update_user(ADMIN, user.id, ui_sign_in=False)

    waiting.then(gone)
    with pytest.raises((NotFoundError, ConflictError)):
        await factor_services.passwords.one_time_password(access, user.id)
    assert factor_services.auth.passwords.stored(user.id) is None


async def test_a_sign_in_that_waits_for_its_code_ends_with_the_password(
    factor_services: Services, factor_clock: Clock
) -> None:
    user, secret, _ = await with_factor(factor_services, factor_clock)
    signed = await factor_services.auth.sign_in("Anna", SECRET, source=SOURCE)
    assert signed.needs_code
    factor_clock.tick(seconds=30)
    _keep(factor_services, user, OTHER, must_change=False)
    code = now_code(secret, factor_clock)
    with pytest.raises(SignInOverError, match="sign in again"):
        factor_services.auth.sign_in_with_code(
            user.id, code, source=SOURCE, stamp=signed.stamp
        )
    assert credentials(factor_services, "auth.signed_in") == []
    # The code was not used up: the sign-in with the new password takes it.
    again = await factor_services.auth.sign_in("Anna", OTHER, source=SOURCE)
    factor_services.auth.sign_in_with_code(
        user.id, code, source=SOURCE, stamp=again.stamp
    )
