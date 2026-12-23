"""Guessed credentials are slowed down (CONCEPT 7.5): the throttle alone,
and through the API and the UI."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.auth.throttle import SignInThrottle
from benethos_mailbox_service.errors import RateLimitedError, UnauthorizedError

from ...clocks import Clock
from ...conftest import ADMIN, CHEAP, admin_bearer, browser_admin
from ...ui_helpers import try_sign_in


@pytest.fixture
def throttle(clock: Clock) -> SignInThrottle:
    return SignInThrottle(
        limit=3,
        window=timedelta(minutes=15),
        lockout=timedelta(minutes=15),
        max_sources=2,
        clock=clock,
    )


def test_below_the_limit_nothing_happens(throttle: SignInThrottle) -> None:
    throttle.failed("a")
    throttle.failed("a")
    throttle.check("a")


def test_the_limit_locks_the_source_out(throttle: SignInThrottle, clock: Clock) -> None:
    for _ in range(3):
        throttle.failed("a")
    with pytest.raises(RateLimitedError) as caught:
        throttle.check("a")
    assert caught.value.retry_after == 15 * 60
    # Another source is not affected.
    throttle.check("b")
    clock.tick(minutes=14)
    with pytest.raises(RateLimitedError) as caught:
        throttle.check("a")
    assert caught.value.retry_after == 60
    clock.tick(minutes=1)
    throttle.check("a")


def test_old_failures_leave_the_window(throttle: SignInThrottle, clock: Clock) -> None:
    throttle.failed("a")
    throttle.failed("a")
    clock.tick(minutes=16)
    throttle.failed("a")
    throttle.check("a")


def test_fewer_failures_allowed_lock_at_the_next_failure(clock: Clock) -> None:
    limit = [5]
    throttle = SignInThrottle(
        limit=lambda: limit[0],
        window=timedelta(minutes=15),
        lockout=timedelta(minutes=15),
        clock=clock,
    )
    throttle.failed("a")
    throttle.failed("a")
    throttle.check("a")
    # The failures counted stay.
    limit[0] = 3
    throttle.check("a")
    throttle.failed("a")
    with pytest.raises(RateLimitedError):
        throttle.check("a")


def test_more_failures_allowed_let_the_next_attempt_count_on(clock: Clock) -> None:
    limit = [2]
    throttle = SignInThrottle(
        limit=lambda: limit[0],
        window=timedelta(minutes=15),
        lockout=timedelta(minutes=15),
        clock=clock,
    )
    throttle.failed("a")
    limit[0] = 4
    throttle.failed("a")
    throttle.failed("a")
    throttle.check("a")
    throttle.failed("a")
    with pytest.raises(RateLimitedError):
        throttle.check("a")


def test_a_lockout_keeps_the_end_it_was_given(clock: Clock) -> None:
    lockout = [timedelta(minutes=15)]
    throttle = SignInThrottle(
        limit=1, window=timedelta(minutes=15), lockout=lambda: lockout[0], clock=clock
    )
    throttle.failed("a")
    lockout[0] = timedelta(minutes=1)
    clock.tick(minutes=2)
    with pytest.raises(RateLimitedError) as caught:
        throttle.check("a")
    assert caught.value.retry_after == 13 * 60
    # One locked after the change waits the new time.
    throttle.failed("b")
    with pytest.raises(RateLimitedError) as caught:
        throttle.check("b")
    assert caught.value.retry_after == 60


def test_a_failure_during_a_lockout_counts_nothing(
    throttle: SignInThrottle, clock: Clock
) -> None:
    assert [throttle.failed("a") for _ in range(3)] == [False, False, True]
    until = throttle._locked["a"]
    clock.tick(minutes=1)
    assert not any(throttle.failed("a") for _ in range(4))
    assert throttle._locked["a"] == until
    # The first failure after it starts a new count.
    clock.tick(minutes=15)
    assert [throttle.failed("a") for _ in range(3)] == [False, False, True]


def test_success_clears_the_source(throttle: SignInThrottle) -> None:
    throttle.failed("a")
    throttle.failed("a")
    throttle.succeeded("a")
    throttle.failed("a")
    throttle.failed("a")
    throttle.check("a")
    throttle.failed("a")
    with pytest.raises(RateLimitedError):
        throttle.check("a")
    throttle.succeeded("a")
    throttle.check("a")


def test_the_number_of_sources_is_capped(throttle: SignInThrottle) -> None:
    for _ in range(2):
        throttle.failed("a")
    throttle.failed("b")
    throttle.failed("c")
    # The failures of the oldest source were forgotten: one more does not
    # lock it.
    throttle.failed("a")
    throttle.check("a")


def test_a_flood_of_sources_frees_no_locked_one(
    throttle: SignInThrottle, clock: Clock
) -> None:
    for _ in range(3):
        throttle.failed("a")
    for source in "bcdef":
        throttle.failed(source)
    with pytest.raises(RateLimitedError):
        throttle.check("a")
    # Lockouts are capped as well: those that ran out go first.
    clock.tick(minutes=16)
    for source in "xy":
        for _ in range(3):
            throttle.failed(source)
    for source in "xy":
        with pytest.raises(RateLimitedError):
            throttle.check(source)
    for _ in range(3):
        throttle.failed("z")
    assert set(throttle._locked) == {"y", "z"}


def test_a_bad_limit_is_refused() -> None:
    with pytest.raises(ValueError):
        SignInThrottle(limit=0)


# --- through the API ------------------------------------------------------------


def test_the_api_locks_a_guessing_client_out(
    settings: Settings, services: Services
) -> None:
    right = admin_bearer(services)
    client = TestClient(create_app(settings, services))
    for _ in range(10):
        wrong = client.get("/v1/accounts", headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401
    locked = client.get("/v1/accounts", headers={"Authorization": "Bearer nope"})
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "rate_limited"
    assert int(locked.headers["Retry-After"]) > 0
    # A valid token passes while its address is locked out: it cannot be
    # guessed, and clients behind one address must not stop each other.
    assert client.get("/v1/accounts", headers=right).status_code == 200
    locked = client.get("/v1/accounts", headers={"Authorization": "Bearer nope"})
    assert locked.status_code == 429


def test_a_missing_token_is_no_guess(settings: Settings, services: Services) -> None:
    admin_bearer(services)
    client = TestClient(create_app(settings, services))
    for _ in range(12):
        assert client.get("/v1/accounts").status_code == 401


def test_a_valid_token_clears_no_count(settings: Settings, services: Services) -> None:
    """A client with a stale token behind a shared address is locked out
    at the tenth failure, however often the others pass in between."""
    right = admin_bearer(services)
    client = TestClient(create_app(settings, services))
    wrong = {"Authorization": "Bearer nope"}
    for _ in range(9):
        assert client.get("/v1/accounts", headers=wrong).status_code == 401
    assert client.get("/v1/accounts", headers=right).status_code == 200
    assert client.get("/v1/accounts", headers=wrong).status_code == 401
    assert client.get("/v1/accounts", headers=wrong).status_code == 429
    assert client.get("/v1/accounts", headers=right).status_code == 200


def test_the_throttle_comes_from_the_settings() -> None:
    settings = Settings(
        storage="memory",
        sign_in_failures=2,
        sign_in_lockout_minutes=1,
        sign_in_name_wait=5,
    )
    services = build_services(settings, password_hasher=CHEAP)
    client = TestClient(create_app(settings, services))
    wrong = {"Authorization": "Bearer nope"}
    name, password = browser_admin(services)
    assert client.get("/v1/accounts", headers=wrong).status_code == 401
    assert client.get("/v1/accounts", headers=wrong).status_code == 401
    locked = client.get("/v1/accounts", headers=wrong)
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) <= 60
    # The name: two failures from anywhere, then it waits five seconds.
    for n in (1, 2):
        with pytest.raises(UnauthorizedError):
            asyncio.run(
                services.auth.sign_in(name, "not the passphrase", source=f"10.0.0.{n}")
            )
    with pytest.raises(RateLimitedError) as caught:
        asyncio.run(services.auth.sign_in(name, password, source="10.0.0.3"))
    assert caught.value.retry_after == 5


@pytest.mark.parametrize("typed", ["Rene\u0301", "Ren\u00e9", "\uff32en\u00e9"])
async def test_every_spelling_of_a_name_counts_for_it(typed: str) -> None:
    """Each of them signs the same user in, so none has a count of its own."""
    settings = Settings(storage="memory", sign_in_failures=2, sign_in_name_wait=5)
    services = build_services(settings, password_hasher=CHEAP)
    services.users.create_user(ADMIN, "Ren\u00e9", [], [], ui_sign_in=True)
    for number, spelling in enumerate(("Rene\u0301", "Ren\u00e9")):
        with pytest.raises(UnauthorizedError):
            await services.auth.sign_in(
                spelling, "not the passphrase", source=f"10.0.0.{number}"
            )
    with pytest.raises(RateLimitedError):
        await services.auth.sign_in(typed, "not the passphrase", source="10.0.0.9")


# --- through the UI, the same throttle ------------------------------------------


def test_the_ui_says_when_a_client_is_locked_out(
    settings: Settings, services: Services
) -> None:
    # The limit on requests would refuse the sign-in page first.
    services.settings.live.take_once()
    services.settings.live.set("rate_limit_anonymous_per_minute", 0, HOST)
    client = TestClient(create_app(settings, services))
    name, password = browser_admin(services)
    for _ in range(10):
        try_sign_in(client, name, "a wrong long passphrase")
    answer = try_sign_in(client, name, password)
    assert answer.headers["location"] == "/ui/login?notice=throttled&minutes=15"
    page = client.get(answer.headers["location"]).text
    assert "Too many failed attempts. Try again in 15 minutes." in page
    assert "mailbox_ui_session" not in client.cookies


def test_a_wrong_token_on_the_api_counts_for_the_ui_too(
    settings: Settings, services: Services
) -> None:
    client = TestClient(create_app(settings, services))
    name, password = browser_admin(services)
    for _ in range(10):
        client.get("/v1/accounts", headers={"Authorization": "Bearer nope"})
    answer = try_sign_in(client, name, password)
    assert "notice=throttled" in answer.headers["location"]
    assert "mailbox_ui_session" not in client.cookies
