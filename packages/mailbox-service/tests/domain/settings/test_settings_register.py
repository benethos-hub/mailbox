"""The register of settings: every field of ``Settings`` in one place,
what each entry shows read from the field itself, and for each entry
whether it is shown, changeable and confirmed."""

from __future__ import annotations

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.settings import (
    AT_START,
    CHANGEABLE,
    GROUPS,
    asks_proof,
    setting_kind,
    variable,
)
from benethos_mailbox_service.domain.settings.register import NOT_SHOWN, STEPS, Entry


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


def test_the_nine_groups_in_their_order() -> None:
    assert [group.name for group in GROUPS] == [
        "sign_in",
        "requests",
        "mail",
        "retention",
        "delivery",
        "sync",
        "accounts",
        "connect",
        "installation",
    ]
    shown = len(Settings.model_fields) - len(AT_START)
    assert shown == 44


def test_the_settings_that_change_while_the_service_runs() -> None:
    # A later stage makes further settings changeable: on purpose, here.
    assert CHANGEABLE == {
        "connect_redirect_hosts",
        "connect_loopback",
        "connect_second_factor",
        "connect_resources",
        "session_idle_hours",
        "session_max_hours",
        "sessions_per_user",
        "shown_once_minutes",
        "sign_in_failures",
        "sign_in_lockout_minutes",
        "sign_in_name_wait",
        "rate_limit_per_minute",
        "rate_limit_anonymous_per_minute",
        "discovery_per_minute",
        "link_seconds",
        "thread_messages",
        "thread_references",
        "changes_days",
        "audit_days",
        "outbox_retry_hours",
        "oauth_microsoft_client_id",
        "oauth_microsoft_client_secret",
        "oauth_microsoft_tenant",
        "oauth_google_client_id",
        "oauth_google_client_secret",
        "webhook_attempts",
        "webhook_first_retry",
        "webhook_longest_retry",
        "webhook_timeout",
        "attach_urls",
        "providers",
        "discovery_ispdb",
        "log_level",
        "sync_interval",
        "sync_idle",
        "imap_requests_per_minute",
        "imap_burst",
        "imap_attempts",
        "imap_first_pause",
        "imap_longest_pause",
    }
    adds = [e.name for group in GROUPS for e in group.entries if e.adds]
    assert adds == ["connect_resources"]


def test_an_entry_says_nothing_and_gets_the_stricter_side() -> None:
    # An entry that leaves a field out is confirmed and not changeable.
    entry = Entry("x", "X", "Help.")
    assert entry.confirm
    assert not entry.changeable
    assert entry.shown


def test_every_change_of_a_connected_app_asks_for_the_password() -> None:
    # Whichever way a change goes, and the import as well.
    assert all(asks_proof(name) for name in CHANGEABLE)
    assert asks_proof("import")


def test_every_setting_is_shown_and_a_secret_changes_with_its_app() -> None:
    assert NOT_SHOWN == frozenset()
    for group in GROUPS:
        for entry in group.entries:
            if entry.changeable and entry.secret_file is not None:
                assert entry.step is not None, entry.name
    assert STEPS == {
        "microsoft": (
            "oauth_microsoft_client_id",
            "oauth_microsoft_client_secret",
            "oauth_microsoft_tenant",
        ),
        "google": ("oauth_google_client_id", "oauth_google_client_secret"),
    }


def test_two_settings_of_the_start_are_shown() -> None:
    at_start = [e for group in GROUPS for e in group.entries if e.at_start]
    assert [e.name for e in at_start] == ["public_url", "connect_server"]
    assert not any(entry.changeable for entry in at_start)
    [installation] = [group for group in GROUPS if group.name == "installation"]
    assert [e.name for e in installation.entries] == [
        "log_level",
        "public_url",
        "connect_server",
    ]


def test_every_group_and_entry_says_what_it_is_in_a_sentence() -> None:
    for group in GROUPS:
        assert group.title and group.description.endswith("."), group.name
        assert len(group.description) <= 160, group.name
        for entry in group.entries:
            assert entry.label and entry.help.endswith("."), entry.name
            assert len(entry.help) <= 160, entry.name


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
