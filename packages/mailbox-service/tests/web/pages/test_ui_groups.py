"""A group of ticks is named for a screen reader: it stands in an element
of the role group, named by the label of its field, and the chip of a
filter says what it removes (docs/mailbox-service/UI.md 8)."""

from __future__ import annotations

from html.parser import HTMLParser

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import ProviderType

from ...conftest import browser_admin, create_account
from ...ui_helpers import sign_in


class _Groups(HTMLParser):
    """The tick groups of a page that no named group holds, and the ids
    and their texts."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[dict[str, str | None]] = []
        self.ids: set[str] = set()
        self.unnamed = 0
        self.names: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if found.get("id"):
            self.ids.add(str(found["id"]))
        if tag in ("input", "br", "img", "meta", "link"):
            return
        classes = str(found.get("class") or "").split()
        named = [
            a
            for a in self.open
            if a.get("role") == "group" or a.get("tag") == "fieldset"
        ]
        if "checks" in classes and found.get("role") != "group" and not named:
            self.unnamed += 1
        if found.get("role") == "group" and found.get("aria-labelledby"):
            self.names.extend(str(found["aria-labelledby"]).split())
        self.open.append({**found, "tag": tag})

    def handle_endtag(self, tag: str) -> None:
        if not any(kept["tag"] == tag for kept in self.open):
            return
        while self.open:
            if self.open.pop()["tag"] == tag:
                break


def _held(page: str) -> _Groups:
    groups = _Groups()
    groups.feed(page)
    return groups


def test_every_group_of_ticks_is_named(
    app_client: TestClient, services: Services
) -> None:
    create_account(services.accounts, ProviderType.MEMORY, "me@example.com")
    sign_in(app_client, *browser_admin(services))
    for path in ("/ui/users/new", "/ui/roles/new", "/ui/webhooks/new", "/ui/accounts"):
        groups = _held(app_client.get(path).text)
        assert groups.unnamed == 0, path
        assert set(groups.names) <= groups.ids, path


def test_a_chip_says_which_filter_it_removes(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    page = app_client.get("/ui/accounts?provider=memory").text
    assert 'aria-label="Remove the filter Provider: Memory"' in page
