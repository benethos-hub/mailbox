"""Users, roles, tokens, passwords and second factors as records, under
the caller's rights (docs/mailbox-service/PERMISSIONS.md). One service each, the rules
they share in ``rules``, what a user may do in effect in ``effective``,
the time zone a user chose for the UI in ``zones``, the apps a user
connected in ``connections``, the grants that follow an account in
``account_grants``, a user's own addresses to fetch a file
from in ``attach_urls``, the rule of a user's description in
``rules``.
"""

from __future__ import annotations

from .account_grants import AccountGrants
from .attach_urls import AddressReview, AttachUrlService, SavedAddresses
from .batch import BATCH_ACTIONS, BatchOutcome, Refused
from .connections import ConnectionService
from .effective import (
    AccountRights,
    CallerConnection,
    Effective,
    EffectiveRights,
    Sending,
)
from .factors import DeviceAdded, SecondFactorService
from .passkeys import PasskeyService, PasskeySetup
from .passwords import OneTimePassword, PasswordService
from .roles import RoleService
from .rules import MAX_DESCRIPTION, UserRules, described, is_template
from .service import UserService
from .tokens import TokenService
from .totp import TotpService, TotpSetup
from .zones import ZoneService

__all__ = [
    "BATCH_ACTIONS",
    "MAX_DESCRIPTION",
    "AccountGrants",
    "AccountRights",
    "AddressReview",
    "AttachUrlService",
    "BatchOutcome",
    "ConnectionService",
    "DeviceAdded",
    "Effective",
    "CallerConnection",
    "EffectiveRights",
    "OneTimePassword",
    "PasskeyService",
    "PasskeySetup",
    "PasswordService",
    "Refused",
    "RoleService",
    "SavedAddresses",
    "SecondFactorService",
    "Sending",
    "TokenService",
    "TotpService",
    "TotpSetup",
    "UserRules",
    "UserService",
    "ZoneService",
    "described",
    "is_template",
]
