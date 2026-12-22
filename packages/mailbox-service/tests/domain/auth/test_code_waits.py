"""Guessing the six digits of an app after the right password: a wait
that grows with the wrong codes in a row, per user and whatever the
address. A passkey and a recovery code pass while it lasts."""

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
from ..factor_helpers import (
    SECRET,
    access_of,
    credentials,
    details,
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


async def test_a_right_code_after_the_wait_clears_it(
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
    for number in range(ROUND - 1):
        with pytest.raises(UnauthorizedError):
            _guess(factor_services, user, 100 + number)
    factor_clock.tick(seconds=61)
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
