"""Proving who calls: tokens, passwords and the brake on guessed
credentials (CONCEPT 7.5).

``AuthService`` turns what a caller presented into an ``Access``.
"""

from __future__ import annotations

from .connections import NO_FACTOR, ConnectionRefusedError, ConnectionTokens
from .devices import MAX_DEVICE_NAME, MAX_DEVICES, SETUP
from .factors import CODE_TRIES, PENDING, SecondFactors
from .passkeys import Answer, Passkeys, Proof
from .passwords import MAX_LENGTH as MAX_PASSWORD
from .passwords import MIN_LENGTH as MIN_PASSWORD
from .passwords import Passwords
from .recovery import HASH_LABEL, RecoveryCodes
from .service import MAX_CODE, MAX_NAME, AuthService
from .signin import SignedIn, SignInState
from .throttle import SignInThrottle
from .tokens import IssuedToken, TokenState, is_api_token
from .totp import Totp

__all__ = [
    "NO_FACTOR",
    "Answer",
    "Proof",
    "CODE_TRIES",
    "MAX_DEVICE_NAME",
    "MAX_DEVICES",
    "PENDING",
    "SETUP",
    "AuthService",
    "ConnectionRefusedError",
    "ConnectionTokens",
    "MAX_CODE",
    "MAX_NAME",
    "MAX_PASSWORD",
    "MIN_PASSWORD",
    "Passkeys",
    "Passwords",
    "HASH_LABEL",
    "IssuedToken",
    "is_api_token",
    "RecoveryCodes",
    "SecondFactors",
    "SignInThrottle",
    "SignInState",
    "SignedIn",
    "TokenState",
    "Totp",
]
