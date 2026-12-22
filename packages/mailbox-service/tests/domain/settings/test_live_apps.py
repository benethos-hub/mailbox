"""The app of each provider among the live settings: its client id, its
secret and, for Microsoft, the tenant change in one step, held to the
checks as a whole. A secret is sealed into its row and read back, never
recorded as a value, and a row the vault cannot open keeps the last
state."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from benethos_mailbox_common.settings import files
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import (
    InMemoryAuditRepository,
    InMemorySettingsRepository,
    Sealed,
    StoredSetting,
)
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.activity.audit import Audit
from benethos_mailbox_service.domain.settings import LiveSettings
from benethos_mailbox_service.domain.settings.state import EVERY
from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    CredentialError,
)

from ...clocks import NOW, Clock

# What stands in for a client secret, never in a record or a line.
HIDDEN = "a-client-secret-never-recorded"
OTHER_HIDDEN = "another-client-secret-never-recorded"
GOOGLE = "oauth_google_client_secret"
MICROSOFT = "oauth_microsoft_client_secret"


class Seals:
    """A vault of one key: what it sealed it opens, what another key
    sealed it refuses."""

    def __init__(self, key_id: str = "key_a") -> None:
        self.key_id = key_id

    def seal(self, label: str, value: SecretStr) -> Sealed:
        text = value.get_secret_value().encode()
        return Sealed(self.key_id, label.encode(), bytes(b ^ 0x5A for b in text))

    def unseal(self, label: str, sealed: Sealed) -> SecretStr:
        if sealed.key_id != self.key_id or sealed.nonce != label.encode():
            raise CredentialError(f"{label} cannot be decrypted")
        return SecretStr(bytes(b ^ 0x5A for b in sealed.ciphertext).decode())


class Built:
    """Live settings on a store of their own, with what the audit kept."""

    def __init__(
        self,
        store: InMemorySettingsRepository | None = None,
        seals: Seals | None = None,
        **named: Any,
    ) -> None:
        self.clock = Clock()
        self.audit = InMemoryAuditRepository()
        self.store = store or InMemorySettingsRepository()
        self.live = LiveSettings(
            Settings.model_validate({"storage": "memory", **named}),
            self.store,
            ActivityLog(self.clock, Audit(self.audit, self.clock)),
            clock=self.clock,
            seals=seals or Seals(),
        )
        self.live.take_once()

    def kept(self) -> list[str]:
        return [
            record.detail or "" for record in self.audit.list(limit=50, before=None)
        ]


def _secret(settings: Settings, name: str) -> str | None:
    value: SecretStr | None = getattr(settings, name)
    return None if value is None else value.get_secret_value()


def test_a_secret_is_sealed_into_its_row_and_read_back() -> None:
    built = Built()
    built.live.set_app(
        "google", {"oauth_google_client_id": "client-1", GOOGLE: HIDDEN}, HOST
    )
    applied = built.live.latest()
    assert applied.settings.oauth_google_client_id == "client-1"
    assert _secret(applied.settings, GOOGLE) == HIDDEN
    row = built.store.state().rows[GOOGLE]
    assert (row.value, row.origin) == (None, "changed")
    assert row.sealed is not None
    assert HIDDEN.encode() not in row.sealed.ciphertext
    # A second reader, as the command line beside the service, reads it.
    again = Built(built.store)
    assert _secret(again.live.latest().settings, GOOGLE) == HIDDEN


def test_a_secret_the_vault_cannot_open_keeps_the_last_state() -> None:
    built = Built()
    built.live.set_app(
        "google", {"oauth_google_client_id": "client-1", GOOGLE: HIDDEN}, HOST
    )
    # A start whose keys do not open the row cannot start on it, and
    # never falls back to no secret.
    with pytest.raises(ConflictError, match=GOOGLE):
        Built(built.store, Seals("key_b"))


def test_a_running_service_keeps_its_state_when_a_row_cannot_be_opened() -> None:
    built = Built()
    applied = built.live.latest()
    sealed = Seals("key_b").seal("setting:" + GOOGLE, SecretStr(HIDDEN))
    built.store.write(
        [
            StoredSetting("oauth_google_client_id", '"client-1"', "changed", NOW),
            StoredSetting(GOOGLE, None, "changed", NOW, sealed),
        ]
    )
    built.clock.now += EVERY
    assert built.live.latest() is applied


def test_the_checks_hold_an_app_as_a_whole() -> None:
    live = Built().live
    with pytest.raises(BadRequestError, match="both its id"):
        live.set_app("google", {"oauth_google_client_id": "client-1"}, HOST)
    with pytest.raises(BadRequestError, match="client id of its app"):
        live.set_app("microsoft", {MICROSOFT: HIDDEN}, HOST)
    with pytest.raises(BadRequestError, match="no setting of the app"):
        live.set_app("google", {"oauth_microsoft_tenant": "consumers"}, HOST)
    assert live.latest().settings.oauth_google_client_id is None


def test_a_new_client_id_takes_no_secret_of_the_app_before() -> None:
    live = Built().live
    live.set_app(
        "microsoft", {"oauth_microsoft_client_id": "app-1", MICROSOFT: HIDDEN}, HOST
    )
    live.set_app("microsoft", {"oauth_microsoft_client_id": "app-2"}, HOST)
    settings = live.latest().settings
    assert settings.oauth_microsoft_client_id == "app-2"
    assert settings.oauth_microsoft_client_secret is None
    # A Google client cannot be without its secret: the check refuses.
    live.set_app("google", {"oauth_google_client_id": "c-1", GOOGLE: HIDDEN}, HOST)
    with pytest.raises(BadRequestError, match="both its id"):
        live.set_app("google", {"oauth_google_client_id": "c-2"}, HOST)


def test_what_is_whole_by_itself_changes_alone() -> None:
    live = Built().live
    live.set_app("google", {"oauth_google_client_id": "c-1", GOOGLE: HIDDEN}, HOST)
    with pytest.raises(BadRequestError, match="set the app google as a whole"):
        live.set("oauth_google_client_id", "c-2", HOST)
    live.set(GOOGLE, OTHER_HIDDEN, HOST)
    live.set("oauth_microsoft_tenant", "consumers", HOST)
    settings = live.latest().settings
    assert settings.oauth_google_client_id == "c-1"
    assert _secret(settings, GOOGLE) == OTHER_HIDDEN
    assert settings.oauth_microsoft_tenant == "consumers"


def test_a_reset_removes_the_app() -> None:
    live = Built().live
    live.set_app("google", {"oauth_google_client_id": "c-1", GOOGLE: HIDDEN}, HOST)
    live.set_app(
        "microsoft",
        {
            "oauth_microsoft_client_id": "app-1",
            MICROSOFT: HIDDEN,
            "oauth_microsoft_tenant": "organizations",
        },
        HOST,
    )
    live.reset("oauth_google_client_id", HOST)
    live.reset_app("microsoft", HOST)
    settings = live.latest().settings
    assert (settings.oauth_google_client_id, settings.oauth_google_client_secret) == (
        None,
        None,
    )
    # Microsoft goes back to the project's app.
    assert settings.oauth_microsoft_client_id is None
    assert settings.oauth_microsoft_client_secret is None
    assert settings.oauth_microsoft_tenant == "common"


def test_what_changes_alone_goes_back_alone() -> None:
    live = Built().live
    live.set_app(
        "microsoft",
        {
            "oauth_microsoft_client_id": "app-1",
            MICROSOFT: HIDDEN,
            "oauth_microsoft_tenant": "organizations",
        },
        HOST,
    )
    live.reset("oauth_microsoft_tenant", HOST)
    settings = live.latest().settings
    assert settings.oauth_microsoft_tenant == "common"
    assert settings.oauth_microsoft_client_id == "app-1"
    assert _secret(settings, MICROSOFT) == HIDDEN
    live.reset(MICROSOFT, HOST)
    settings = live.latest().settings
    assert settings.oauth_microsoft_client_id == "app-1"
    assert _secret(settings, MICROSOFT) is None


def test_an_app_the_configuration_does_not_name_is_not_taken() -> None:
    built = Built()
    built.live.set_app(
        "google", {"oauth_google_client_id": "c-1", GOOGLE: HIDDEN}, HOST
    )
    before = built.store.state()
    with pytest.raises(ConflictError, match="names no app google"):
        built.live.take_app("google", HOST)
    assert built.store.state() == before


def test_the_app_the_configuration_names_is_taken_with_its_secret(
    tmp_path: Path,
) -> None:
    secret = tmp_path / "google-secret"
    secret.write_text(HIDDEN, encoding="utf-8")
    built = Built()
    named = Built(
        built.store,
        oauth_google_client_id="c-1",
        oauth_google_client_secret_file=secret,
    )
    outside = named.live.take("oauth_google_client_id", HOST)
    assert outside == (
        "the file MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET_FILE names",
    )
    settings = named.live.latest().settings
    assert _secret(settings, GOOGLE) == HIDDEN
    # The database rules it: the file is not read again.
    assert settings.oauth_google_client_secret_file is None
    assert named.store.state().rows[GOOGLE].origin == "outside"


def test_the_import_takes_the_apps_and_names_where_a_secret_stays() -> None:
    store = InMemorySettingsRepository()
    store.write([], source="configuration")
    built = Built(
        store, oauth_google_client_id="c-1", oauth_google_client_secret=HIDDEN
    )
    done = built.live.import_settings(HOST)
    assert {"oauth_google_client_id", GOOGLE} <= set(done.taken)
    assert done.outside == ("MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET",)
    assert _secret(built.live.latest().settings, GOOGLE) == HIDDEN
    # Back to the file: the secret is named, never written.
    built.live.set(GOOGLE, OTHER_HIDDEN, HOST)
    lines = built.live.use_file(HOST).lines
    assert not any(OTHER_HIDDEN in line or HIDDEN in line for line in lines)
    assert any(
        line.startswith("# MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET:")
        for line in lines
    )


def test_a_new_installation_seals_the_secret_at_its_start(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        built = Built(oauth_google_client_id="c-1", oauth_google_client_secret=HIDDEN)
    assert _secret(built.live.latest().settings, GOOGLE) == HIDDEN
    assert built.store.state().rows[GOOGLE].sealed is not None
    assert "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET: remove it there" in caplog.text
    assert HIDDEN not in caplog.text


def test_without_keys_an_app_with_a_secret_waits_for_them() -> None:
    class NoKeys(Seals):
        def seal(self, label: str, value: SecretStr) -> Sealed:
            raise ConflictError("the keys of the service are not set up")

    built = Built(
        seals=NoKeys(), oauth_google_client_id="c-1", oauth_google_client_secret=HIDDEN
    )
    rows = built.store.state().rows
    assert "oauth_google_client_id" not in rows and GOOGLE not in rows
    # The configuration's applies until a start with keys takes it.
    assert _secret(built.live.latest().settings, GOOGLE) == HIDDEN
    taken = Built(
        built.store, oauth_google_client_id="c-1", oauth_google_client_secret=HIDDEN
    )
    assert taken.store.state().rows[GOOGLE].sealed is not None


def test_a_secret_is_recorded_as_set_never_as_its_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    built = Built()
    with caplog.at_level(logging.DEBUG):
        built.live.set_app(
            "google", {"oauth_google_client_id": "c-1", GOOGLE: HIDDEN}, HOST
        )
        built.live.set(GOOGLE, OTHER_HIDDEN, HOST)
        built.live.reset_app("google", HOST)
    kept = "\n".join(built.kept())
    assert f"changed the setting {GOOGLE}: not set to set" in kept
    assert f"changed the setting {GOOGLE}: set to set" in kept
    assert "changed the setting oauth_google_client_id:  to c-1" in kept
    for text in (HIDDEN, OTHER_HIDDEN):
        assert text not in kept
        assert text not in caplog.text


def test_an_app_that_lacks_a_setting_keeps_the_others() -> None:
    """As after a version that adds one to the step: the app and its
    secret stay, the new setting is added at its default."""
    built = Built()
    built.live.set_app(
        "microsoft", {"oauth_microsoft_client_id": "app-1", MICROSOFT: HIDDEN}, HOST
    )
    rows = built.store.state().rows
    del rows["oauth_microsoft_tenant"]
    store = InMemorySettingsRepository()
    store.write(list(rows.values()))
    # The configuration names another app: nothing of it is mixed in.
    again = Built(
        store, oauth_microsoft_client_id="other", oauth_microsoft_tenant="consumers"
    )
    settings = again.live.latest().settings
    assert settings.oauth_microsoft_client_id == "app-1"
    assert _secret(settings, MICROSOFT) == HIDDEN
    assert settings.oauth_microsoft_tenant == "common"
    assert store.state().rows["oauth_microsoft_tenant"].origin == "default"


def test_an_import_after_use_file_names_a_stored_app_that_differs() -> None:
    built = Built()
    built.live.set_app(
        "microsoft", {"oauth_microsoft_client_id": "app-1", MICROSOFT: HIDDEN}, HOST
    )
    built.live.use_file(HOST)
    again = Built(built.store, oauth_microsoft_client_id="app-of-the-file")
    before = built.store.state()
    named = ("oauth_microsoft_client_id", MICROSOFT)
    assert set(again.live.import_others()) == set(named)
    with pytest.raises(ConflictError, match="oauth_microsoft_client_id"):
        again.live.import_settings(HOST)
    assert built.store.state() == before
    done = again.live.import_settings(HOST, overwrite=True)
    assert set(done.overwritten) == set(named)
    settings = again.live.latest().settings
    assert settings.oauth_microsoft_client_id == "app-of-the-file"
    assert _secret(settings, MICROSOFT) is None


def test_a_client_id_alone_is_held_to_the_rule_of_the_app() -> None:
    live = Built().live
    with pytest.raises(BadRequestError, match="both its id"):
        live.app_after("google", {"oauth_google_client_id": "client-1"})
    with pytest.raises(BadRequestError, match="both its id"):
        live.set_app("google", {"oauth_google_client_id": "client-1"}, HOST)


def test_every_line_of_the_way_back_is_loaded_again(tmp_path: Path) -> None:
    built = Built(providers=["imap"], audit_days=30, link_seconds=60)
    for name in ("providers", "audit_days"):
        built.live.reset(name, HOST)
    built.live.set("attach_urls", ["https://files.example.org/a"], HOST)
    lines = built.live.use_file(HOST).lines
    assert "MAILBOX_SERVICE_PROVIDERS=[]" in lines
    named = tmp_path / "service.env"
    named.write_text("\n".join(lines), encoding="utf-8")
    again = files.load(Settings, named)
    assert (again.providers, again.audit_days) == ([], 90)
    assert again.attach_urls == ["https://files.example.org/a"]
