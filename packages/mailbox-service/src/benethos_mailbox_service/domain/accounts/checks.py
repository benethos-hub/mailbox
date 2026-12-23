"""What an account's settings and credentials must pass before they are
stored: a display name on one line, no secret among the settings, every
host one the service may connect to, and a login with a throwaway
adapter.

``AccountService`` decides when each check runs and stores what passed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from pydantic import SecretStr

from benethos_mailbox_common.log import redact

from ...common.hosts import is_server
from ...common.names import breaks_line, half_character
from ...data.models import Abilities, Account, ProviderType
from ...data.protocols import HostCheck, Tokens
from ...data.providers import CredentialReader, Host, ProviderSettings, hosts_in
from ...errors import BadRequestError, MailboxServiceError
from .adapters import REFRESH_TOKEN, Adapters

if TYPE_CHECKING:
    from .service import Rename

# The display name goes into the From of every send, on one line, and
# into the log. No line break, no other control character.
LONGEST_NAME = 200

# Settings are returned to callers. A secret belongs in the credentials,
# which never are.
_SECRET_WORDS = ("password", "secret", "token", "credential", "apikey", "api_key")
# The longest name of a credential.
LONGEST_CREDENTIAL_NAME = 64


class AccountChecks:
    """The checks that reach out: the hosts of the settings, and a login.
    Without ``check_host``, every host that is a name or an address
    passes."""

    def __init__(self, adapters: Adapters, check_host: HostCheck | None) -> None:
        self._adapters = adapters
        # Every host in an account's settings passes this before the first
        # connection: the service must not be pointed into its own network.
        self._check_host = check_host

    async def login(
        self,
        provider: ProviderType,
        settings: ProviderSettings,
        read: CredentialReader,
        secrets: dict[str, SecretStr],
        signed_in: Tokens | None = None,
    ) -> Abilities:
        """Log in once with a throwaway adapter, and ask the server what
        the account can do. A refresh token it is handed lands in
        ``secrets``, to be stored with the rest."""
        for value in secrets.values():
            # Typed in just now: a failed login must not show it.
            redact.note(value.get_secret_value())
        probe = self._adapters.build(
            provider,
            settings,
            read,
            lambda value: secrets.__setitem__(REFRESH_TOKEN, value),
            signed_in,
        )
        try:
            await probe.verify()
            return await probe.abilities()
        finally:
            await probe.close()

    async def hosts(
        self, provider: ProviderType, settings: Mapping[str, object]
    ) -> None:
        """Refuse settings that point the service at a host it may not
        connect to, before any adapter is built: ``host``, ``smtp_host`` and
        any other ``*_host``. A host that is no name and no address is
        refused before it is looked up. Without a check, every other host
        passes."""
        named_hosts = hosts_in(provider, settings)
        for named in named_hosts:
            if not isinstance(settings[named.key], str):
                # An adapter would take a number for an address.
                raise BadRequestError(f"settings.{named.key} must be a host name")
            if not is_server(named.host):
                raise BadRequestError(
                    f"{named.key} is not a host name or an IP address"
                )
        if self._check_host is None:
            return
        for named in named_hosts:
            try:
                address = await self._check_host(named.host, named.port)
            except MailboxServiceError as exc:
                raise BadRequestError(exc.message) from None
            if address is None:
                raise BadRequestError(f"{named.key}: {named.host} does not resolve")


def one_line_name(name: str | None) -> None:
    if name is None:
        return
    if len(name) > LONGEST_NAME:
        raise BadRequestError(
            f"the display name is longer than {LONGEST_NAME} characters"
        )
    broken = breaks_line("the display name", name)
    if broken is not None:
        raise BadRequestError(broken)


def merge_settings(
    before: dict[str, str | int | bool],
    defaults: Mapping[str, str | int | bool],
    settings: Mapping[str, str | int | bool | None],
) -> dict[str, str | int | bool]:
    """The settings with the changes. A setting removed falls back to
    what the provider assumes."""
    result = dict(before)
    for key, value in settings.items():
        if value is None:
            result.pop(key, None)
            if key in defaults:
                result[key] = defaults[key]
        else:
            result[key] = value
    return result


def moved_to(
    provider: ProviderType, before: Mapping[str, object], after: Mapping[str, object]
) -> str | None:
    """The key of the first server ``after`` names that ``before`` did
    not, such as ``smtp_host``: by host, port and security, as the adapter
    connects, so a port left to its default counts as the one it stands
    for (decided 2026-12-23). None where no server is new: one removed
    moves nothing."""

    def places(settings: Mapping[str, object]) -> list[Host]:
        return [
            replace(named, host=named.host.casefold())
            for named in hosts_in(provider, settings)
        ]

    known = places(before)
    return next((named.key for named in places(after) if named not in known), None)


def what_changed(
    account: Account,
    rename: Rename | None,
    changed: bool,
    secrets: Mapping[str, SecretStr],
) -> list[str]:
    """What an update changes, for the audit: never a secret's value."""
    what = []
    if rename is not None and rename.display_name != account.display_name:
        what.append("display name")
    if changed:
        what.append("settings")
    return what + sorted(secrets)


def no_secrets_in(settings: Mapping[str, object] | None) -> None:
    for key in settings or {}:
        if any(word in key.lower().replace("-", "_") for word in _SECRET_WORDS):
            raise BadRequestError(
                f"{key} looks like a secret: pass it in credentials, which are "
                "stored encrypted and never returned, not in settings"
            )


def settings_to_store(settings: Mapping[str, object] | None) -> None:
    """The caller names a setting itself, and every list of accounts shows
    it with its value: a value none can write would fail that list for
    everyone. A setting to remove passes, whatever its name."""
    for name, value in (settings or {}).items():
        if value is None:
            continue
        broken = breaks_line("the name of a setting", name)
        if broken is not None:
            raise BadRequestError(broken)
        if isinstance(value, str) and ("\x00" in value or half_character(value)):
            raise BadRequestError(
                f"the setting {name} holds a NUL or half of a character"
            )


def named_to_store(credentials: Mapping[str, SecretStr] | None) -> None:
    """The caller names a credential itself, and the name is part of the
    key it is stored by: PostgreSQL takes no NUL in a text, and no value
    of thousands of bytes in a key. Its value is encrypted as UTF-8."""
    for name, value in (credentials or {}).items():
        broken = breaks_line("the name of a credential", name)
        if broken is not None:
            raise BadRequestError(broken)
        if len(name) > LONGEST_CREDENTIAL_NAME:
            raise BadRequestError(
                "the name of a credential is longer than "
                f"{LONGEST_CREDENTIAL_NAME} characters"
            )
        if half_character(value.get_secret_value()):
            raise BadRequestError(f"the credential {name} holds half of a character")


def pending(secrets: Mapping[str, SecretStr], field: str) -> SecretStr:
    try:
        return secrets[field]
    except KeyError:
        raise BadRequestError(f"the account needs the credential {field}") from None
