"""The register of settings: every field of ``Settings`` in one place,
and what each entry shows read from the field itself."""

from __future__ import annotations

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.system.settings import (
    AT_START,
    GROUPS,
    setting_kind,
    variable,
)


def _placed() -> list[str]:
    names: list[str] = []
    for group in GROUPS:
        for entry in group.entries:
            names.append(entry.name)
            if entry.secret_file is not None:
                names.append(entry.secret_file)
    return names + sorted(AT_START)


def test_every_field_of_the_settings_stands_in_one_place() -> None:
    placed = _placed()
    assert len(placed) == len(set(placed))
    assert set(placed) == set(Settings.model_fields)


def test_the_five_groups_in_their_order() -> None:
    assert [group.name for group in GROUPS] == [
        "limits",
        "retention",
        "connect",
        "running",
        "identities",
    ]
    runtime = len(Settings.model_fields) - len(AT_START)
    assert runtime == 41


def test_a_secret_names_its_file_and_nothing_else_does() -> None:
    for group in GROUPS:
        for entry in group.entries:
            annotation = Settings.model_fields[entry.name].annotation
            secret = setting_kind(annotation) == "secret"
            assert secret == (entry.secret_file is not None), entry.name


def test_the_kinds_come_from_the_fields() -> None:
    fields = Settings.model_fields
    assert setting_kind(fields["rate_limit_per_minute"].annotation) == "integer"
    assert setting_kind(fields["webhook_timeout"].annotation) == "number"
    assert setting_kind(fields["sync_idle"].annotation) == "boolean"
    assert setting_kind(fields["providers"].annotation) == "list"
    assert setting_kind(fields["oauth_microsoft_tenant"].annotation) == "text"
    assert setting_kind(fields["oauth_google_client_secret"].annotation) == "secret"


def test_the_variable_is_the_one_the_environment_names() -> None:
    assert variable("audit_days") == "MAILBOX_SERVICE_AUDIT_DAYS"


def test_no_secret_value_and_no_path_stays_at_runtime() -> None:
    # The master key and the paths of the start are in no group.
    assert {"master_key", "key_file", "data_dir", "database_url"} <= AT_START
