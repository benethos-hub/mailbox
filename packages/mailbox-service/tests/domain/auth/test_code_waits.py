"""Guessing the six digits of an app after the right password: a wait
that grows with the wrong codes, per user and whatever the address. The
owner's own sign-ins hand nobody a new start. A passkey and a recovery
code pass while it lasts."""

from __future__ import annotations

from datetime import timedelta

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.domain.auth.code_waits import LONGEST, ROUND, CodeWaits
from benethos_mailbox_service.errors import (
    BadRequestError,
    CodeWaitError,
    RateLimitedError,
    UnauthorizedError,
)

from ...clocks import Clock
from ...conftest import ADMIN
from ...passkey_fake import Authenticator
from ..factor_helpers import (
    SECRET,
    access_of,
    add_device,
    add_passkey,
    credentials,
    details,
    device_id,
    now_code,
    second_step,
    with_factor,
)


def _guess(services: Services, user: User, number: int) -> None:
    """A wrong code, from an address of its own."""
    stored = services.auth.passwords.stored(user.id)
    assert stored is not None
    source = f"10.{number // 65536 % 256}.{number // 256 % 256}.{number % 256}"
    services.auth.sign_in_with_code(
        user.id, "000000", source=source, stamp=stored.updated_at
    )


async def test_a_day_of_guessing_from_any_address_checks_few_codes(
    factor_services: Services, factor_clock: Clock
) -> None:
    """LIMITS.md names the number."""
    user, _, _ = await with_factor(factor_services, factor_clock)
    end = factor_clock() + timedelta(days=1)
    checked = number = 0
    while factor_clock() < end:
        number += 1
        try:
            _guess(factor_services, user, number)
        except UnauthorizedError:
            checked += 1
        except RateLimitedError as exc:
            factor_clock.tick(seconds=exc.retry_after)
    assert checked == 55
    # Each round is in the audit, with the wait it began.
    waits = details(factor_services, "auth.code_braked")
    assert any("1 minute" in text for text in waits)
    assert len(waits) == 11


async def test_the_sign_ins_of_the_owner_hand_out_no_new_start(
    factor_services: Services, factor_clock: Clock
) -> None:
    """LIMITS.md names the numbers. The owner signs in once a day."""
    user, _, codes = await with_factor(factor_services, factor_clock)
    checked: list[int] = []
    number = 0
    for day in range(7):
        end = factor_clock() + timedelta(days=1)
        checked.append(0)
        while factor_clock() < end:
            number += 1
            try:
                _guess(factor_services, user, number)
            except UnauthorizedError:
                checked[-1] += 1
            except RateLimitedError as exc:
                left = (end - factor_clock()).total_seconds()
                factor_clock.tick(seconds=min(exc.retry_after, left))
        # The brake on the name lasts a minute.
        factor_clock.tick(seconds=61)
        second_step(factor_services, user, codes[day])
    assert checked[0] == 55
    assert sum(checked[1:]) <= 6 * ROUND


async def test_a_right_code_after_the_wait_keeps_the_count(
    factor_services: Services, factor_clock: Clock
) -> None:
    user, secret, _ = await with_factor(factor_services, factor_clock)
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, number)
    # Also a right one waits.
    with pytest.raises(CodeWaitError, match="in 1 minute. A passkey or a recovery"):
        second_step(factor_services, user, now_code(secret, factor_clock))
    factor_clock.tick(seconds=61)
    second_step(factor_services, user, now_code(secret, factor_clock))
    factor_clock.tick(seconds=61)
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, 100 + number)
    with pytest.raises(CodeWaitError, match="in 2 minutes"):
        second_step(factor_services, user, now_code(secret, factor_clock))


async def test_a_new_password_ends_the_wait(
    factor_services: Services, factor_clock: Clock
) -> None:
    """Whoever guessed knew the one before."""
    user, secret, _ = await with_factor(factor_services, factor_clock)
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, number)
    await factor_services.passwords.set_password(ADMIN, user.id, "a new passphrase")
    second_step(factor_services, user, now_code(secret, factor_clock))


async def test_the_owner_ends_the_wait_with_a_new_password(
    factor_services: Services, factor_clock: Clock
) -> None:
    user, secret, codes = await with_factor(factor_services, factor_clock)
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, number)
    await factor_services.passwords.change_password(
        access_of(factor_services, user), SECRET, "a new passphrase", codes[0]
    )
    second_step(factor_services, user, now_code(secret, factor_clock))


@pytest.mark.parametrize("way", ["whole", "host", "device", "passkey"])
async def test_a_device_added_after_the_factor_was_removed_does_not_wait(
    factor_services: Services, factor_clock: Clock, way: str
) -> None:
    user, _, codes = await with_factor(factor_services, factor_clock)
    if way == "passkey":
        await add_passkey(factor_services, user, Authenticator(), "Laptop", codes[0])
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, number)
    if way == "whole":
        factor_services.factors.remove(ADMIN, user.id)
    elif way == "host":
        factor_services.factors.reset("Anna")
    elif way == "passkey":
        phone = device_id(factor_services, user, "Phone")
        factor_services.totp.remove_device(ADMIN, user.id, phone)
        [laptop] = factor_services.factors.mine(
            access_of(factor_services, user)
        ).passkeys
        factor_services.passkeys.remove_passkey(ADMIN, user.id, laptop.id)
    else:
        only = device_id(factor_services, user, "Phone")
        factor_services.totp.remove_device(ADMIN, user.id, only)
    secret, _ = await add_device(factor_services, user, factor_clock, "New phone")
    factor_clock.tick(seconds=30)
    second_step(factor_services, user, now_code(secret, factor_clock))


async def test_a_recovery_code_passes_while_the_app_waits(
    factor_services: Services, factor_clock: Clock
) -> None:
    user, _, codes = await with_factor(factor_services, factor_clock)
    for number in range(ROUND):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, number)
    assert second_step(factor_services, user, codes[0]).factor is not None
    assert credentials(factor_services, "auth.signed_in") == ["password+recovery"]


async def test_a_step_confirmed_with_a_code_waits_as_well(
    factor_services: Services, factor_clock: Clock
) -> None:
    user, secret, codes = await with_factor(factor_services, factor_clock)
    access = access_of(factor_services, user)
    for _ in range(ROUND):
        with pytest.raises(BadRequestError, match="code is not right"):
            await factor_services.factors.renew_codes(access, SECRET, "000000")
    with pytest.raises(CodeWaitError):
        await factor_services.factors.renew_codes(
            access, SECRET, now_code(secret, factor_clock)
        )
    await factor_services.factors.renew_codes(access, SECRET, codes[0])


def test_the_wait_doubles_up_to_a_day() -> None:
    clock = Clock()
    waits = CodeWaits(clock)
    begun = []
    for _ in range(ROUND * 13):
        wait = waits.failed("usr")
        if wait is not None:
            begun.append(wait)
            clock.tick(seconds=wait.total_seconds())
    minutes = [int(wait.total_seconds() // 60) for wait in begun]
    assert minutes[:11] == [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]
    assert begun[11:] == [LONGEST, LONGEST]
    # Another user counts for itself.
    waits.check("other")


def test_a_day_without_a_wrong_code_takes_a_round_off() -> None:
    clock = Clock()
    waits = CodeWaits(clock)

    def round_of_wrong_codes() -> int:
        [wait] = [w for _ in range(ROUND) if (w := waits.failed("usr"))]
        return int(wait.total_seconds() // 60)

    # A long attack counts no further than what reaches the longest wait.
    for _ in range(40):
        round_of_wrong_codes()
    assert round_of_wrong_codes() == 24 * 60
    clock.tick(days=10)
    assert round_of_wrong_codes() == 4
    clock.tick(days=30)
    assert round_of_wrong_codes() == 1
