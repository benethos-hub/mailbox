"""The app of a provider with one setting this version cannot read. The
whole app is unread then, and other values stand in for it. A change that
names a part is refused, so those never overwrite what is stored."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import (
    InMemorySettingsRepository,
    Sealed,
    StoredSetting,
)
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.settings import LiveSettings
from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    CredentialError,
)

from ...clocks import NOW

CLIENT_ID = "oauth_microsoft_client_id"
SECRET = "oauth_microsoft_client_secret"
TENANT = "oauth_microsoft_tenant"
# What stands in for a client secret.
HIDDEN = "a-client-secret-never-recorded"
# A tenant as a version before took it.
OLD_FORM = '"https://login.example.org/contoso"'


class Vault:
    """Opens what it sealed, nothing while it is ``shut``."""

    shut = False

    def seal(self, label: str, value: SecretStr) -> Sealed:
        return Sealed("key_a", b"", value.get_secret_value()[::-1].encode())

    def unseal(self, label: str, sealed: Sealed) -> SecretStr:
        if self.shut:
            raise CredentialError(f"{label} cannot be decrypted")
        return SecretStr(sealed.ciphertext.decode()[::-1])


def _live(
    store: InMemorySettingsRepository, vault: Vault, *, lenient: bool = False
) -> LiveSettings:
    start = Settings.model_validate({"storage": "memory"})
    return LiveSettings(start, store, ActivityLog(), seals=vault, lenient=lenient)


def _of_another_version() -> tuple[InMemorySettingsRepository, Vault]:
    store, vault = InMemorySettingsRepository(), Vault()
    live = _live(store, vault)
    live.take_once()
    live.set_app("microsoft", {CLIENT_ID: "app-1", SECRET: HIDDEN}, HOST)
    store.write([StoredSetting(TENANT, OLD_FORM, "changed", NOW)])
    return store, vault


def _with_another_key() -> tuple[InMemorySettingsRepository, Vault]:
    store, vault = InMemorySettingsRepository(), Vault()
    live = _live(store, vault)
    live.take_once()
    live.set_app("microsoft", {CLIENT_ID: "app-1", SECRET: HIDDEN}, HOST)
    vault.shut = True
    return store, vault


@pytest.mark.parametrize("made", [_of_another_version, _with_another_key])
@pytest.mark.parametrize(
    "change",
    [
        lambda live: live.set(TENANT, "contoso.example", HOST),
        lambda live: live.reset(TENANT, HOST),
        lambda live: live.reset(SECRET, HOST),
        lambda live: live.set_app("microsoft", {TENANT: "contoso.example"}, HOST),
        lambda live: live.app_after("microsoft", {CLIENT_ID: "app-2"}),
    ],
)
def test_a_change_of_a_part_is_refused_and_every_row_stays(
    made: Callable[[], tuple[InMemorySettingsRepository, Vault]],
    change: Callable[[LiveSettings], Any],
) -> None:
    store, vault = made()
    before = store.state()
    command = _live(store, vault, lenient=True)
    assert command.now().unread == (CLIENT_ID, SECRET, TENANT)
    with pytest.raises(BadRequestError, match="every setting of the app microsoft"):
        change(command)
    assert store.state() == before


def test_the_app_named_as_a_whole_is_written_and_a_start_reads_it() -> None:
    store, vault = _of_another_version()
    whole = {CLIENT_ID: "app-1", SECRET: HIDDEN, TENANT: "contoso.example"}
    _live(store, vault, lenient=True).set_app("microsoft", whole, HOST)
    started = _live(store, vault)
    started.take_once()
    settings = started.current()
    held = settings.oauth_microsoft_client_secret
    assert settings.oauth_microsoft_client_id == "app-1"
    assert settings.oauth_microsoft_tenant == "contoso.example"
    assert held is not None and held.get_secret_value() == HIDDEN


@pytest.mark.parametrize(
    "remove",
    [
        lambda live: live.reset_app("microsoft", HOST),
        # A client id goes back with its whole app.
        lambda live: live.reset(CLIENT_ID, HOST),
    ],
)
def test_the_app_removed_leaves_a_start_nothing_it_cannot_read(
    remove: Callable[[LiveSettings], None],
) -> None:
    store, vault = _with_another_key()
    remove(_live(store, vault, lenient=True))
    started = _live(store, vault)
    started.take_once()
    assert started.current().oauth_microsoft_client_id is None


def test_the_start_names_the_way_of_an_app_and_of_a_setting() -> None:
    store, vault = _of_another_version()
    with pytest.raises(ConflictError, match="settings app microsoft --remove") as said:
        _live(store, vault).take_once()
    assert "settings unset" not in str(said.value)
    store.write([StoredSetting("audit_days", "999999", "changed", NOW)])
    with pytest.raises(ConflictError, match="settings unset.*settings app microsoft"):
        _live(store, vault).take_once()
