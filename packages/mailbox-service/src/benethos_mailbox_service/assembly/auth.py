"""The auth service on the base: sign-in, its throttles and the tokens
of connected apps, each limit read from the settings as they apply."""

from __future__ import annotations

from datetime import timedelta

from ..data.connect import AuthorizationServer
from ..data.secrets import PasswordHasher
from ..domain.auth import (
    AuthService,
    ConnectionTokens,
    Passwords,
    SecondFactors,
    SignInThrottle,
)
from .base import Base


def auth_service(
    base: Base,
    password_hasher: PasswordHasher | None,
    factors: SecondFactors,
    server: AuthorizationServer | None = None,
) -> AuthService:
    """The auth service. With ``server`` it takes the tokens of connected
    apps for the resources of the settings."""
    settings, repositories, clock = base.settings, base.repositories, base.clock
    live = base.live

    def failures() -> int:
        return live.current().sign_in_failures

    def lockout() -> timedelta:
        return timedelta(minutes=live.current().sign_in_lockout_minutes)

    def name_wait() -> timedelta:
        return timedelta(seconds=live.current().sign_in_name_wait)

    return AuthService(
        repositories.users,
        repositories.roles,
        repositories.tokens,
        Passwords(
            repositories.passwords,
            password_hasher,
            clock=clock,
            at_once=settings.password_hashes_at_once,
        ),
        clock=clock,
        throttle=SignInThrottle(failures, window=lockout, lockout=lockout, clock=clock),
        names=SignInThrottle(failures, window=lockout, lockout=name_wait, clock=clock),
        activity=base.activity,
        factors=factors,
        callers=repositories.callers,
        connections=(
            ConnectionTokens(
                server, lambda: base.live.current().connect_resources, clock=clock
            )
            if server is not None
            else None
        ),
        connect_second_factor=lambda: base.live.current().connect_second_factor,
    )
