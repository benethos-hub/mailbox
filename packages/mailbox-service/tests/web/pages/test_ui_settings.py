"""The settings that apply in the configuration UI: a card per group for
a user with ``get_settings``, a field for each one changed here once the
database is their source, in one form with Save and Discard at the head
of the page, and the steps of their own beside it. The save itself:
``test_ui_settings_save.py``."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST

from ...conftest import CHEAP, browser_admin, browser_user
from ...ui_helpers import post, sign_in

MCP = "https://mcp.example.org/mcp"
ADDED = "https://mcp-added.example.org/mcp"

# What stands in for a client secret here, never on the page.
NEVER_SHOWN = "never-shown-on-the-page"


@pytest.fixture
def running() -> Iterator[tuple[TestClient, Services]]:
    settings = Settings(
        storage="memory",
        audit_days=30,
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
        connect_resources=[MCP],
        connect_loopback=True,
    )
    services = build_services(settings, password_hasher=CHEAP)
    with TestClient(create_app(settings, services)) as client:
        yield client, services


def test_the_admin_sees_a_card_per_group(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    assert 'href="/ui/settings"' in client.get("/ui").text
    answer = client.get("/ui/settings")
    assert answer.status_code == 200
    page = answer.text
    assert 'href="/ui/settings" class="active"' in page
    for title in (
        "Sign-in and sessions",
        "Request limits",
        "Reading and sharing mail",
        "Retention",
        "Sending and webhooks",
        "Sync with the mail servers",
        "Connecting accounts",
        "Connected apps",
        "This installation",
    ):
        assert f"<h2>{title}</h2>" in page
    assert "How long the service keeps its records." in page
    # Fields that change something in the groups changed here alone.
    main = page.split("<main", 1)[-1].split("</main>", 1)[0]
    cards = [
        part.split("</details>", 1)[0]
        for part in main.split('<details class="card"')[1:]
    ]
    assert len(cards) == 9
    changed = [
        re.findall(r"<h2>(.*?)</h2>", c)[0] for c in cards if "data-setting=" in c
    ]
    assert changed == [
        "Sign-in and sessions",
        "Request limits",
        "Reading and sharing mail",
        "Retention",
        "Sending and webhooks",
        "Sync with the mail servers",
        "Connecting accounts",
        "Connected apps",
        "This installation",
    ]
    assert "experimental" in main
    assert "read at the start" in main


def test_each_value_says_where_it_comes_from(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    audit = page.split("Days an audit record is kept", 1)[1].split("</dd>", 1)[0]
    assert "30" in audit and "from the configuration" in audit
    assert "MAILBOX_SERVICE_AUDIT_DAYS" in audit
    client_id = _app_row(page, "Google client", "Client id")
    assert client_id.split("<dd>", 1)[1].split()[0] == "client.example.org"
    assert "from the configuration" in client_id
    changes = page.split("Days a change is kept", 1)[1].split("</dd>", 1)[0]
    assert "7" in changes and ">default<" in changes


def test_a_secret_shows_only_whether_it_is_set(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    google = _app_row(page, "Google client", "Client secret")
    assert "set" in google and "not set" not in google
    microsoft = _app_row(page, "Microsoft app", "Client secret")
    assert "not set" in microsoft
    assert NEVER_SHOWN not in page


def test_the_right_of_its_own_opens_the_page(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_user(services, service=["settings.manage"]))
    assert 'href="/ui/settings"' in client.get("/ui").text
    assert client.get("/ui/settings").status_code == 200


def test_hidden_and_refused_without_the_right(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_user(services, service=["users.manage", "metrics"]))
    assert 'href="/ui/settings"' not in client.get("/ui").text
    assert client.get("/ui/settings").status_code == 403


def _admin(running: tuple[TestClient, Services]) -> tuple[TestClient, Services, str]:
    client, services = running
    name, password = browser_admin(services)
    sign_in(client, name, password)
    return client, services, password


def test_the_import_takes_the_settings_into_the_database(
    running: tuple[TestClient, Services],
) -> None:
    client, services, password = _admin(running)
    live = services.settings.live
    live.use_file(HOST)
    page = client.get("/ui/settings").text
    assert "Take into the database" in page
    assert 'data-setting="connect_loopback"' not in page
    assert "data-save-head" not in page
    post(client, "/ui/settings/import", {"password": password})
    assert live.latest().source == "database"
    assert "Take into the database" not in client.get("/ui/settings").text


def _open(page: str) -> list[str]:
    """The groups the page shows open."""
    return re.findall(r'<details class="card" id="group-([a-z_]+)" open>', page)


def test_the_groups_are_folded_and_one_opens_by_its_name(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    assert _open(page) == []
    assert "7 settings.</span>" in page
    assert _open(client.get("/ui/settings?open=retention").text) == ["retention"]
    assert len(_open(client.get("/ui/settings?open=all").text)) == 9
    assert 'data-open-all><svg class="i"' in page and "#arrows-collapse" in page
    assert _open(client.get("/ui/settings?open=nothing").text) == []


def test_the_head_saves_the_form_and_the_steps_of_their_own_wait(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    head = page.split('<div class="right">', 1)[1].split("</header>", 1)[0]
    assert 'form="settings-form" name="step" value="review" formnovalidate' in head
    assert "data-discard" in head and "Discard the changes?" in head
    assert '<form method="post" action="/ui/settings" id="settings-form"' in page
    assert 'name="s.session_idle_hours" value="8" inputmode="decimal"' in page
    assert 'name="s.connect_loopback" value="1" data-value checked' in page
    assert "data-own-note" not in page
    assert "data-own-step" in page and "data-own-wait hidden" in page
    assert "icons.svg#arrows-expand" in page and "icons.svg#arrows-collapse" in page
    assert "data-open-all" in page and "data-fold-all" in page


def test_the_search_lists_the_settings_that_hold_a_text(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings", params={"q": "audit record"}).text
    assert _open(page) == ["retention"]
    assert "Days an audit record is kept" in page
    assert "Days a change is kept" not in page
    whole = client.get("/ui/settings", params={"q": "keeps its records"}).text
    assert "Days a change is kept" in whole
    assert "Open all" not in page
    secret = client.get("/ui/settings", params={"q": NEVER_SHOWN}).text
    assert "No setting holds these words." in secret
    none = client.get("/ui/settings", params={"q": "no such words at all"}).text
    assert "No setting holds these words." in none
    assert 'href="/ui/settings"' in none


def test_the_line_under_the_heading_says_what_holds_now(
    running: tuple[TestClient, Services],
) -> None:
    client, services, _ = _admin(running)
    database = client.get("/ui/settings").text
    assert "A field changes its setting with Save." in database
    assert "A setting tagged read at the start changes in the configuration" in (
        database
    )
    assert "marked changeable" not in database
    services.settings.live.use_file(HOST)
    configuration = client.get("/ui/settings").text
    assert "Take them into the database to change them here." in configuration
    assert "A field changes its setting with Save." not in configuration
    assert "marked changeable" not in configuration


def _app_row(page: str, title: str, label: str) -> str:
    """What the block of the app ``title`` shows for its ``label``."""
    return _row(page.split(f"<dt>{title}</dt>", 1)[1], label)


def _row(page: str, label: str) -> str:
    """What the page shows for the setting with ``label``."""
    return page.split(f"<dt>{label}</dt>", 1)[1].split("</dd>", 1)[0]


def test_a_setting_s_row_reads_field_tag_help_variable(
    running: tuple[TestClient, Services],
) -> None:
    client, services, _ = _admin(running)
    page = client.get("/ui/settings").text
    audit = _row(page, "Days an audit record is kept")
    order = [
        audit.index('data-setting="audit_days"'),
        audit.index("from the configuration"),
        audit.index("It holds for sends and administration."),
        audit.index("MAILBOX_SERVICE_AUDIT_DAYS"),
    ]
    assert order == sorted(order), order
    assert audit.rstrip().endswith("MAILBOX_SERVICE_AUDIT_DAYS</span>")
    # Read at the start: the value, its tags, the help, the variable.
    public = _row(page, "Public address")
    order = [
        public.index("read at the start"),
        public.index("Browsers and apps reach the service there."),
        public.index("MAILBOX_SERVICE_PUBLIC_URL"),
    ]
    assert order == sorted(order), order
    assert page.count('<dl class="facts settings">') == 9


def _chips(page: str) -> list[tuple[str, str]]:
    """The label and the link of each chip of the page's bar."""
    return [
        (label.strip(), html.unescape(link))
        for link, label in re.findall(
            r'<a class="chip" href="([^"]*)"[^>]*>([^<]*)<', page
        )
    ]


def test_the_bar_filters_by_group_and_by_not_default(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    assert '<select id="f-filter-group" name="group"' in page
    assert '<option value="retention">Retention</option>' in page
    assert 'name="moved"' in page
    one = client.get("/ui/settings", params={"group": "retention"}).text
    assert _open(one) == ["retention"]
    assert "Days a change is kept" in one and "Days an audit record is kept" in one
    assert _chips(one) == [("Group: Retention", "/ui/settings")]
    moved = client.get("/ui/settings", params={"moved": "1"}).text
    assert "Days an audit record is kept" in moved
    assert "Days a change is kept" not in moved
    assert "retention" in _open(moved) and "sign_in" not in _open(moved)
    assert _chips(moved) == [("not default", "/ui/settings")]
    both = client.get("/ui/settings", params={"group": "retention", "moved": "1"})
    assert _chips(both.text) == [
        ("Group: Retention", "/ui/settings?moved=1"),
        ("not default", "/ui/settings?group=retention"),
    ]
    none = client.get("/ui/settings", params={"group": "sign_in", "moved": "1"}).text
    assert "No setting matches the filters." in none
    # A filtered page shows its groups open: Open all and Fold all go.
    assert "data-open-all" not in one and "data-fold-all" not in one


def test_open_all_and_fold_all_stand_in_the_head(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    head = page.split('<div class="right">', 1)[1].split("</header>", 1)[0]
    assert head.index("data-open-all") < head.index("data-fold-all")
    assert head.index("data-fold-all") < head.index("data-save-count")
    main = page.split("<main", 1)[1]
    assert "data-open-all" not in main


def test_one_audit_link_for_the_page_and_a_tag_where_not_default(
    running: tuple[TestClient, Services],
) -> None:
    client, _, _ = _admin(running)
    page = client.get("/ui/settings").text
    assert page.count("/ui/audit?activity=system.setting_changed") == 1
    head = page.split('<div class="right">', 1)[1].split("</header>", 1)[0]
    assert "Changes in the audit" in head
    summary = re.search(r'id="group-retention".*?</summary>', page, re.S)
    assert summary and '<span class="tag">1 not default</span>' in summary[0]
    untouched = re.search(r'id="group-sign_in".*?</summary>', page, re.S)
    assert untouched and "not default" not in untouched[0]


def test_where_a_value_comes_from_has_one_word(
    running: tuple[TestClient, Services],
) -> None:
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    # The configuration is explained once, in the head of the page.
    explained = "the configuration, that is the settings file and the environment"
    assert page.count(explained) == 1
    assert page.count("settings file") == 1 and "the environment" in page
    tags = set(re.findall(r'<span class="tag"[^>]*>([a-z ]+)</span>', page))
    assert {"default", "from the configuration"} <= tags
    assert "set outside" not in page and "from the settings file" not in page


def test_every_field_is_named_by_its_setting(
    running: tuple[TestClient, Services],
) -> None:
    """A screen reader that walks the form hears which setting it is in,
    a switch among them, whose word on the page is "On" alone."""
    client, services = running
    sign_in(client, *browser_admin(services))
    page = client.get("/ui/settings").text
    kinds = set()
    for label, value in re.findall(
        r"<dt>([^<]*).*?</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S
    ):
        named = re.findall(r'aria-label="([^"]*)"', value)
        for control in re.findall(r'<(?:input|select) [^>]*name="s\.[^>]*>', value):
            if "data-tick" in control:
                continue
            kinds.add("new" if "data-list-new" in control else control.split()[1])
            said = re.search(r'aria-label="([^"]*)"', control)
            assert said is not None, control
            assert label.strip() in said[1], control
        if "data-tick" in value:
            assert label.strip() in named, label
    assert {'type="checkbox"', "new"} < kinds
