"""A stored setting this version cannot read, and values that do not hold
together: a command goes on without them and can mend them, an import
stores none, and what is written was worked out from the newest state."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import (
    InMemorySettingsRepository,
    StoredSetting,
)
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.settings import LiveSettings
from benethos_mailbox_service.errors import BadRequestError, ConflictError

from ...clocks import NOW


def _live(
    store: InMemorySettingsRepository, *, lenient: bool = False, **named: Any
) -> LiveSettings:
    start = Settings.model_validate({"storage": "memory", **named})
    return LiveSettings(start, store, ActivityLog(), lenient=lenient)


def _row(name: str, value: str) -> StoredSetting:
    return StoredSetting(name, value, "changed", NOW)


def _taken(*rows: StoredSetting) -> InMemorySettingsRepository:
    """A store of a service that started once, then ``rows`` as another
    version left them."""
    store = InMemorySettingsRepository()
    _live(store).take_once()
    store.write(rows)
    return store


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("audit_days", "999999"),
        ("providers", '["fax"]'),
        ("connect_resources", '["not a url"]'),
        ("attach_urls", '["https://files.example.org:0/a"]'),
        ("attach_urls", '["https://files.example.org/a/..;/b"]'),
        ("attach_urls", '["https://files.example.org/%ff"]'),
        ("webhook_timeout", "{not json"),
    ],
)
def test_a_command_goes_on_without_a_row_it_cannot_read(name: str, value: str) -> None:
    store = _taken(_row(name, value), _row("link_seconds", "300"))
    command = _live(store, lenient=True)
    applied = command.now()
    assert applied.unread == (name,)
    # The value of the start for it, every other row as stored.
    assert getattr(applied.settings, name) == getattr(command.start, name)
    assert applied.settings.link_seconds == 300
    with pytest.raises(ConflictError, match=f"{name}.*settings unset"):
        _live(store).take_once()
    command.reset(name, HOST)
    assert _live(store).now().unread == ()


def test_two_stored_values_that_contradict_each_other_are_both_named() -> None:
    store = _taken(
        _row("webhook_first_retry", "600"),
        _row("webhook_longest_retry", "100"),
        _row("link_seconds", "300"),
    )
    applied = _live(store, lenient=True).now()
    assert applied.unread == ("webhook_first_retry", "webhook_longest_retry")
    assert applied.settings.link_seconds == 300
    assert applied.settings.webhook_longest_retry == 3600


def test_values_that_hold_only_together_stay_beside_a_row_that_is_refused() -> None:
    store = _taken(
        _row("webhook_first_retry", "5"),
        _row("webhook_longest_retry", "10"),
        _row("audit_days", "999999"),
    )
    applied = _live(store, lenient=True).now()
    assert applied.unread == ("audit_days",)
    assert applied.settings.webhook_longest_retry == 10


def test_a_change_that_was_written_reports_no_error_of_another_row() -> None:
    store = _taken(_row("webhook_attempts", "{not json"))
    live = _live(store)
    live.set("link_seconds", 300, HOST)
    assert store.state().rows["link_seconds"].value == "300"


def test_a_start_stores_no_value_that_contradicts_one_stored() -> None:
    store = _taken(_row("webhook_first_retry", "600"))
    rows = store.state().rows
    del rows["webhook_longest_retry"]
    store = InMemorySettingsRepository()
    store.write(list(rows.values()))
    with pytest.raises(BadRequestError, match="webhook_longest_retry must not"):
        _live(store, webhook_longest_retry=100).take_once()
    assert "webhook_longest_retry" not in store.state().rows


def test_an_import_that_does_not_hold_with_the_stored_values_writes_nothing() -> None:
    store = _taken(_row("webhook_first_retry", "600"))
    before = store.state()
    live = _live(store, webhook_longest_retry=100)
    with pytest.raises(BadRequestError, match="webhook_first_retry"):
        live.import_settings(HOST, overwrite=True)
    assert store.state() == before


def test_an_import_names_a_row_it_cannot_read_and_replaces_it_on_the_word() -> None:
    store = _taken(_row("audit_days", "999999"))
    store.write([], source="configuration")
    live = _live(store)
    assert live.import_others() == ("audit_days",)
    with pytest.raises(ConflictError, match="other values for audit_days"):
        live.import_settings(HOST)
    live.import_settings(HOST, overwrite=True)
    assert _live(store).now().settings.audit_days == 90


class _Raced(InMemorySettingsRepository):
    """A store another writer reaches between the look and the write."""

    def __init__(self) -> None:
        super().__init__()
        self.meanwhile: list[StoredSetting] = []

    def write(self, rows: Any, **how: Any) -> None:
        if self.meanwhile and "at" in how:
            meanwhile, self.meanwhile = self.meanwhile, []
            super().write(meanwhile)
        super().write(rows, **how)


def test_a_change_worked_out_from_an_older_state_is_refused() -> None:
    store = _Raced()
    live = _live(store)
    live.take_once()
    store.meanwhile = [_row("webhook_longest_retry", "100")]
    with pytest.raises(ConflictError, match="changed meanwhile"):
        live.set("webhook_first_retry", 600, HOST)
    assert store.state().rows["webhook_first_retry"].value is None
    # Held to the state there is now, it is refused for its rule.
    with pytest.raises(BadRequestError, match="must not be shorter"):
        live.set("webhook_first_retry", 600, HOST)


@pytest.mark.parametrize(
    ("name", "entries"),
    [
        ("connect_redirect_hosts", ["example.org", "Example.ORG"]),
        ("attach_urls", ["https://files.example.org/a", "https://files.example.org/a"]),
        ("providers", ["imap", "IMAP"]),
    ],
)
def test_an_entry_named_twice_is_refused_on_the_host_as_on_the_page(
    name: str, entries: list[str]
) -> None:
    store = _taken()
    with pytest.raises(BadRequestError, match=f"{name} names an entry twice"):
        _live(store).set(name, entries, HOST)
    # The configuration may repeat one: it counts once.
    start = Settings.model_validate({"storage": "memory", name: entries})
    assert len(getattr(start, name)) == 1


def test_the_days_of_a_row_that_cannot_be_read_keep_every_record() -> None:
    """The value of the start stands in for it, which may be shorter: no
    command removes records by it."""
    store = _taken(_row("audit_days", "999999"), _row("changes_days", "3"))
    command = _live(store, lenient=True)
    assert command.current().audit_days == 90
    assert command.days("audit_days") == 0
    assert command.days("changes_days") == 3
    command.set("audit_days", 36500, HOST)
    assert command.days("audit_days") == 36500


def test_the_checks_do_not_read_the_database_password_again(tmp_path: Path) -> None:
    """A secret store that writes the file anew leaves it empty for a
    moment."""
    password = tmp_path / "password.txt"
    password.write_text("only-for-this-test", encoding="utf-8")
    start = Settings.model_validate(
        {
            "storage": "postgres",
            "database_url": "postgresql://mailbox@localhost:5432/mailbox",
            "database_password_file": password,
        }
    )
    live = LiveSettings(start, _taken(), ActivityLog())
    password.write_text("", encoding="utf-8")
    live.set("link_seconds", 300, HOST)
    assert live.latest().unread == ()
    assert live.current().link_seconds == 300


def test_the_checks_do_not_read_the_environment_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live = _live(_taken())
    monkeypatch.setenv("MAILBOX_SERVICE_ATTACH_URLS", "[broken")
    live.set("link_seconds", 300, HOST)
    assert live.current().link_seconds == 300


@pytest.mark.parametrize(
    "tenant",
    [
        "https://login.example.org/contoso",
        "contoso.example/",
        "contoso .example",
        "a\n",
    ],
)
def test_a_text_that_is_no_tenant_is_refused(tenant: str) -> None:
    store = _taken()
    live = _live(store)
    before = store.state()
    with pytest.raises(BadRequestError, match="one tenant") as refused:
        live.set("oauth_microsoft_tenant", tenant, HOST)
    assert tenant not in str(refused.value)
    assert store.state() == before


@pytest.mark.parametrize(
    "address",
    [
        "",
        "not a url",
        "http://mcp.example.org/mcp",
        "https://user:word@mcp.example.org/mcp",
        "https://mcp.example.org/mcp?key=1",
        "https://mcp.example.org/mcp#x",
    ],
)
def test_an_address_of_an_mcp_server_is_checked_without_a_connect_server(
    address: str,
) -> None:
    live = _live(_taken())
    with pytest.raises(BadRequestError, match="connect_resources holds a value"):
        live.set("connect_resources", [address], HOST)
