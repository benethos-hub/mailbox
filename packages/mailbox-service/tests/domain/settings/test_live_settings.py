"""The settings that apply now (concept 7.10): the changeable ones from
the database once it is their source, taken once at the start, changed
under the checks of the start, and seen by a second reader within
seconds."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from pydantic import ValidationError

from benethos_mailbox_common.settings import files
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import (
    InMemoryAuditRepository,
    InMemorySettingsRepository,
    StoredSetting,
)
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.activity.audit import Audit
from benethos_mailbox_service.domain.settings import LiveSettings
from benethos_mailbox_service.domain.settings.register import CHANGEABLE
from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    StorageUnavailableError,
)

from ...clocks import NOW, Clock

MCP = "https://mcp.example.org/mcp"
OTHER = "https://other.example.org/mcp"
CONNECT: dict[str, Any] = {
    "storage": "memory",
    "public_url": "https://mail.example.org",
    "connect_server": "hydra",
    "connect_admin_url": "https://hydra.example.org:4445",
    "connect_resources": [MCP],
}


class Built:
    """Live settings on a store of their own, with what the audit kept."""

    def __init__(self, start: Settings, store: InMemorySettingsRepository) -> None:
        self.clock = Clock()
        self.audit = InMemoryAuditRepository()
        self.store = store
        self.live = LiveSettings(
            start,
            store,
            ActivityLog(self.clock, Audit(self.audit, self.clock)),
            clock=self.clock,
        )

    def kept(self) -> list[str]:
        return [
            record.detail or "" for record in self.audit.list(limit=50, before=None)
        ]


def _built(store: InMemorySettingsRepository | None = None, **named: Any) -> Built:
    return Built(
        Settings.model_validate({**CONNECT, **named}),
        store or InMemorySettingsRepository(),
    )


def _configured(store: InMemorySettingsRepository) -> InMemorySettingsRepository:
    """``store`` with the configuration as the source, an installation
    of today before its import."""
    store.write([], source="configuration")
    return store


def test_a_setting_made_changeable_later_is_taken_at_the_next_start() -> None:
    # An installation that took only the settings of connected apps into
    # the database, started by a version that changes more of them.
    first = _built()
    first.live.take_once()
    kept = [
        row
        for name, row in first.store.state().rows.items()
        if name.startswith("connect_")
    ]
    store = InMemorySettingsRepository()
    store.write(kept, source="database")
    later = _built(store, session_idle_hours=2, rate_limit_per_minute=7)
    later.live.take_once()
    rows = store.state().rows
    assert sorted(rows) == sorted(CHANGEABLE)
    assert (rows["session_idle_hours"].value, rows["session_idle_hours"].origin) == (
        "2.0",
        "outside",
    )
    assert rows["rate_limit_per_minute"].origin == "outside"
    assert rows["link_seconds"].origin == "default"
    assert later.live.current().session_idle_hours == 2
    assert later.live.current().rate_limit_per_minute == 7


def test_a_new_installation_takes_the_configuration_once() -> None:
    built = _built(connect_loopback=True)
    built.live.take_once()
    rows = built.store.state().rows
    assert sorted(rows) == sorted(CHANGEABLE)
    assert (rows["connect_loopback"].value, rows["connect_loopback"].origin) == (
        "true",
        "outside",
    )
    assert (
        rows["connect_second_factor"].value,
        rows["connect_second_factor"].origin,
    ) == (
        None,
        "default",
    )
    # The MCP instances start empty: the configuration always applies.
    assert rows["connect_resources"].origin == "default"
    assert built.live.current().connect_loopback is True
    # The service took them, and the audit keeps what someone did.
    assert built.kept() == []


def test_a_row_already_there_is_kept_at_the_next_start() -> None:
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write([StoredSetting("connect_loopback", "true", "changed", NOW)])
    again = _built(store)
    again.live.take_once()
    assert again.live.current().connect_loopback is True
    assert store.state().rows["connect_loopback"].origin == "changed"


def test_a_value_named_otherwise_is_logged_by_its_name_alone(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write([StoredSetting("connect_loopback", "false", "changed", NOW)])
    with caplog.at_level(logging.INFO):
        _built(store, connect_loopback=True).live.take_once()
    said = [r.getMessage() for r in caplog.records if ".activity." in r.name]
    assert len(said) == 1
    assert "connect_loopback" in said[0]
    assert "true" not in said[0].lower().split("connect_loopback")[1]


def test_the_configuration_as_the_source_changes_nothing() -> None:
    store = _configured(InMemorySettingsRepository())
    built = _built(store, connect_loopback=True)
    built.live.take_once()
    assert store.state().rows == {}
    assert built.live.current().connect_loopback is True
    with pytest.raises(ConflictError, match="import them first"):
        built.live.set("connect_loopback", False, HOST)


def test_a_change_applies_and_the_audit_keeps_before_and_after() -> None:
    built = _built()
    built.live.take_once()
    built.live.set("connect_loopback", True, HOST)
    assert built.live.current().connect_loopback is True
    assert built.store.state().rows["connect_loopback"].origin == "changed"
    assert built.kept() == ["changed the setting connect_loopback: false to true"]


def test_back_to_the_default_keeps_a_row_that_says_so() -> None:
    built = _built(connect_second_factor=False)
    built.live.take_once()
    built.live.reset("connect_second_factor", HOST)
    row = built.store.state().rows["connect_second_factor"]
    assert (row.value, row.origin) == (None, "default")
    assert built.live.current().connect_second_factor is True


def test_take_sets_the_value_the_configuration_names() -> None:
    built = _built(connect_loopback=True)
    built.live.take_once()
    built.live.set("connect_loopback", False, HOST)
    built.live.take("connect_loopback", HOST)
    assert built.live.current().connect_loopback is True
    assert built.store.state().rows["connect_loopback"].origin == "outside"
    with pytest.raises(ConflictError, match="names no value"):
        built.live.take("connect_second_factor", HOST)


def test_the_mcp_instances_add_to_the_configuration() -> None:
    built = _built()
    built.live.take_once()
    built.live.set("connect_resources", [OTHER], HOST)
    assert built.live.current().connect_resources == [MCP, OTHER]
    with pytest.raises(BadRequestError, match="names .* already"):
        built.live.set("connect_resources", [MCP], HOST)
    with pytest.raises(ConflictError, match="always holds"):
        built.live.take("connect_resources", HOST)
    built.live.reset("connect_resources", HOST)
    assert built.live.current().connect_resources == [MCP]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("connect_redirect_hosts", ["not a host"]),
        ("connect_loopback", "maybe"),
        ("connect_second_factor", "maybe"),
        ("connect_resources", ["http://plain.example.org/mcp"]),
    ],
)
def test_a_value_the_start_refuses_is_refused_with_its_message(
    name: str, value: Any
) -> None:
    with pytest.raises(ValidationError) as at_start:
        Settings.model_validate({**CONNECT, name: value})
    message = "wrong settings: " + "; ".join(files.problems(Settings, at_start.value))
    built = _built()
    built.live.take_once()
    with pytest.raises(BadRequestError) as here:
        built.live.set(name, value, HOST)
    assert str(here.value) == message


def test_what_cannot_change_is_refused() -> None:
    built = _built()
    built.live.take_once()
    with pytest.raises(NotFoundError):
        built.live.set("no_such_setting", 1, HOST)
    with pytest.raises(BadRequestError, match="changes with the app"):
        built.live.set("oauth_microsoft_client_id", "other", HOST)
    with pytest.raises(ConflictError, match="read from the configuration"):
        built.live.set("public_url", "https://other.example.org", HOST)


def test_the_import_names_other_values_and_overwrites_on_the_word() -> None:
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write([StoredSetting("connect_loopback", "false", "changed", NOW)])
    _configured(store)
    built = _built(store, connect_loopback=True)
    with pytest.raises(ConflictError, match="connect_loopback"):
        built.live.import_settings(HOST)
    assert store.state().source == "configuration"
    done = built.live.import_settings(HOST, overwrite=True)
    assert done.overwritten == ("connect_loopback",)
    assert "connect_loopback" in done.taken
    assert store.state().source == "database"
    assert built.live.current().connect_loopback is True


def test_the_way_back_names_the_lines_a_settings_file_needs() -> None:
    built = _built()
    built.live.take_once()
    built.live.set("connect_loopback", True, HOST)
    done = built.live.use_file(HOST)
    assert done.lines == ("MAILBOX_SERVICE_CONNECT_LOOPBACK=true",)
    assert done.unread == ()
    assert built.store.state().source == "configuration"
    assert built.live.current().connect_loopback is False
    with pytest.raises(ConflictError, match="already"):
        built.live.use_file(HOST)


def test_the_audit_names_each_change_of_the_source() -> None:
    built = _built(connect_loopback=True)
    built.live.take_once()
    built.live.use_file(HOST)
    assert "configuration" in built.kept()[0]
    built.clock.tick(seconds=1)  # the newest first, by its time
    built.live.import_settings(HOST)
    assert built.kept()[0].startswith("took ")
    assert "connect_loopback" in built.kept()[0]
    assert len(built.kept()) == 2


def test_an_import_names_what_is_stored_otherwise_alone() -> None:
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write(
        [
            StoredSetting("audit_days", "60", "changed", NOW),
            StoredSetting("link_seconds", "30", "changed", NOW),
        ]
    )
    named = _built(
        _configured(store),
        audit_days=30,
        link_seconds=30,
        oauth_microsoft_client_id="app-1",
    )
    assert named.live.import_others() == ("audit_days", "oauth_microsoft_client_id")


def test_a_value_taken_is_held_to_the_others() -> None:
    built = _built(webhook_first_retry=600)
    built.live.take_once()
    built.live.set("webhook_first_retry", 5, HOST)
    built.live.set("webhook_longest_retry", 100, HOST)
    before = built.store.state()
    with pytest.raises(BadRequestError, match="must not be shorter"):
        built.live.take("webhook_first_retry", HOST)
    assert built.store.state() == before


def test_a_change_elsewhere_is_seen_once_the_seconds_passed() -> None:
    store = InMemorySettingsRepository()
    service = _built(store)
    service.live.take_once()
    assert service.live.current().connect_loopback is False
    _built(store).live.set("connect_loopback", True, HOST)
    service.clock.tick(seconds=4)
    assert service.live.current().connect_loopback is False
    service.clock.tick(seconds=2)
    assert service.live.current().connect_loopback is True


def test_what_follows_the_process_is_told_each_new_state() -> None:
    store = InMemorySettingsRepository()
    service = _built(store)
    service.live.take_once()
    told: list[str] = []
    service.live.follow(lambda now: told.append(now.log_level))
    service.live.current()
    assert told == []
    # A change here is told at once, before any request reads it.
    service.live.set("log_level", "debug", HOST)
    assert told == ["debug"]
    # One from beside the service when it next looks at the store.
    _built(store).live.set("log_level", "warning", HOST)
    service.clock.tick(seconds=6)
    service.live.current()
    assert told == ["debug", "warning"]


def test_without_a_connect_server_the_group_still_changes() -> None:
    built = Built(Settings(storage="memory"), InMemorySettingsRepository())
    built.live.take_once()
    built.live.set("connect_redirect_hosts", ["claude.ai"], HOST)
    assert built.live.current().connect_redirect_hosts == ["claude.ai"]
    assert NOW == built.clock()


class Away(InMemorySettingsRepository):
    """A store whose database goes away on the word."""

    def __init__(self) -> None:
        super().__init__()
        self.away = False

    def counter(self) -> int:
        if self.away:
            raise StorageUnavailableError(5, "gone")
        return super().counter()


def test_a_database_away_at_a_re_read_keeps_the_last_state() -> None:
    store = Away()
    built = _built(store)
    built.live.take_once()
    built.live.set("connect_loopback", True, HOST)
    assert built.live.current().connect_loopback is True
    store.away = True
    built.clock.tick(seconds=10)
    assert built.live.current().connect_loopback is True


def test_a_row_this_version_cannot_read_keeps_the_last_state(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = InMemorySettingsRepository()
    built = _built(store)
    built.live.take_once()
    built.live.set("connect_loopback", True, HOST)
    assert built.live.current().connect_loopback is True
    # As a later version might have written it.
    store.write([StoredSetting("connect_loopback", '"maybe"', "changed", NOW)])
    built.clock.tick(seconds=10)
    with caplog.at_level(logging.ERROR):
        assert built.live.current().connect_loopback is True
    [said] = [r for r in caplog.records if ".activity." in r.name]
    assert said.levelno == logging.ERROR
    assert "connect_loopback" in said.getMessage()
    assert "maybe" not in said.getMessage()


def test_a_start_on_a_row_it_cannot_read_names_it_and_the_way_out() -> None:
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write([StoredSetting("connect_loopback", '"maybe"', "changed", NOW)])
    again = _built(store)
    with pytest.raises(ConflictError, match="connect_loopback.*settings unset"):
        again.live.take_once()
    # Set back to its default from the host, the service starts again.
    again.live.reset("connect_loopback", HOST)
    _built(store).live.take_once()


def test_a_stored_number_that_is_not_finite_is_a_row_it_cannot_read() -> None:
    """Stored before the checks refused it: the start names the setting
    and the way out, as for any row it cannot read."""
    store = InMemorySettingsRepository()
    _built(store).live.take_once()
    store.write([StoredSetting("webhook_timeout", "Infinity", "changed", NOW)])
    with pytest.raises(ConflictError, match="webhook_timeout.*settings unset"):
        _built(store).live.take_once()
