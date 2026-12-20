"""A secret among the settings through the whole service: sealed by the
vault under its master key into the database, opened again by a second
service on the same database, and never in the audit or the log."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.domain.activity import HOST

from ..conftest import ADMIN

# The vault needs a key to seal.
pytestmark = pytest.mark.usefixtures("master_key")

# What stands in for a client secret, never in a record or a line.
HIDDEN = "a-client-secret-sealed-by-the-vault"


def test_a_secret_set_is_sealed_and_read_by_a_second_service(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(storage="sqlite", data_dir=tmp_path)
    first = build_services(settings)
    first.vault.initialize()
    with caplog.at_level(logging.DEBUG):
        first.settings.live.set_app(
            "google",
            {
                "oauth_google_client_id": "client-1",
                "oauth_google_client_secret": HIDDEN,
            },
            HOST,
        )
    row = first.repositories.settings.state().rows["oauth_google_client_secret"]
    assert row.value is None and row.sealed is not None
    assert HIDDEN.encode() not in row.sealed.ciphertext
    second = build_services(settings)
    applied = second.settings.live.latest().settings
    assert applied.oauth_google_client_secret is not None
    assert applied.oauth_google_client_secret.get_secret_value() == HIDDEN
    # The service offers sign-in with the client it holds now.
    assert second.adapters.signs_in_with_oauth(ProviderType.GMAIL)
    kept = [r.detail or "" for r in first.audit.list_activity(ADMIN, limit=50).items]
    assert any("oauth_google_client_secret: not set to set" in d for d in kept)
    assert HIDDEN not in "\n".join(kept)
    assert HIDDEN not in caplog.text
    first.close()
    second.close()


def test_a_secret_file_the_configuration_names_and_cannot_be_read_stops_the_start(
    tmp_path: Path,
) -> None:
    settings = Settings(
        storage="sqlite",
        data_dir=tmp_path,
        oauth_google_client_id="client-1",
        oauth_google_client_secret_file=tmp_path / "no-such-file",
    )
    with pytest.raises(OSError, match="no-such-file"):
        build_services(settings)


def test_a_secret_file_is_not_read_once_the_database_holds_the_app(
    tmp_path: Path,
) -> None:
    secret = tmp_path / "google-secret"
    secret.write_text(HIDDEN, encoding="utf-8")
    settings = Settings(
        storage="sqlite",
        data_dir=tmp_path,
        oauth_google_client_id="client-1",
        oauth_google_client_secret_file=secret,
    )
    first = build_services(settings)
    first.vault.initialize()
    # The start before the keys left the app to the configuration.
    first.settings.live.take_once()
    first.close()
    secret.unlink()
    second = build_services(settings)
    applied = second.settings.live.latest().settings
    assert applied.oauth_google_client_secret is not None
    assert applied.oauth_google_client_secret.get_secret_value() == HIDDEN
    assert second.adapters.signs_in_with_oauth(ProviderType.GMAIL)
    second.close()
