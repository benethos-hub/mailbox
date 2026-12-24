"""The pages show the values of the API in their words (UI 4.7)."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    AccountStatus,
    DiscoverySourceName,
    ProviderType,
    SourceOutcome,
)
from benethos_mailbox_service.web.pages.words import WORDS, provider_word

from ...ui_helpers import csrf_of
from .page_walk_helpers import walked_from

pytestmark = pytest.mark.usefixtures("master_key")
OPTION = re.compile(r'<option value="([^"]+)"[^>]*>([^<]*)</option>')


def _options(page: str, name: str) -> dict[str, str]:
    """The options of the select ``name`` of a page, value to label."""
    select = re.search(rf'<select[^>]*name="{name}"[^>]*>(.*?)</select>', page, re.S)
    assert select is not None, name
    return {v: html.unescape(label).strip() for v, label in OPTION.findall(select[1])}


def test_the_status_of_an_account_has_one_word(
    ui: TestClient, services: Services, account_id: str
) -> None:
    services.repositories.accounts.set_status(account_id, AccountStatus.NEEDS_REAUTH)
    page = ui.get("/ui/accounts").text
    assert _options(page, "status")["needs_reauth"] == "needs new credentials"
    assert '<span class="tag bad">needs new credentials</span>' in page
    assert ">needs_reauth<" not in page


def test_a_kind_of_account_is_named_and_offered_only_where_it_is(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get("/ui/accounts").text
    offered = _options(page, "provider")
    assert offered["imap"] == "IMAP" and offered["microsoft"] == "Microsoft"
    # The kind for tests and trying is no choice the installation offers.
    assert "memory" not in offered
    assert "<td>Memory" in page
    chosen = ui.get("/ui/accounts", params={"provider": "memory"}).text
    assert _options(chosen, "provider")["memory"] == "Memory"
    assert "Provider: Memory" in chosen


def test_the_states_of_the_outbox_have_their_words(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/outbox").text
    assert _options(page, "state")["copying"] == "copying to Sent"


def test_a_send_says_how_and_why_in_words(ui: TestClient, account_id: str) -> None:
    form = ui.get(f"/ui/accounts/{account_id}/compose").text
    key = re.search(r'name="idempotency_key" value="([^"]+)"', form)
    assert key is not None
    fields = {
        "csrf_token": csrf_of(form),
        "idempotency_key": key[1],
        "to": "bob@example.org",
        "subject": "Hello",
        "text": "Hi",
        "do": "send",
    }
    assert "Sent." in ui.post(f"/ui/accounts/{account_id}/compose", data=fields).text
    page = ui.get("/ui/sends").text
    assert _options(page, "outcome") == {v: v for v in WORDS["send_outcome"]}
    assert "<th>Sent</th>" in page and "<th>How</th>" not in page
    assert "<td>at once</td>" in page


def test_the_mail_search_counts_its_accounts(ui: TestClient, account_id: str) -> None:
    page = ui.get("/ui/mail", params={"account": account_id}).text
    assert "of 1 account, newest first" in page
    assert "account(s)" not in page


def test_writing_a_mail_has_one_word(ui: TestClient, account_id: str) -> None:
    for path in ("mail", "drafts"):
        page = ui.get(f"/ui/accounts/{account_id}/{path}").text
        assert "New message</a>" in page and ">Write<" not in page
    assert "<h1>New message</h1>" in ui.get(f"/ui/accounts/{account_id}/compose").text


# The choices that name records of the installation by their own names, and
# the activities, which are named as the API names them.
_RECORDS = {
    "activity",
    "folder",
    "parent",
    "account",
    "account_id",
    "role",
    "load",
    "user",
}
SELECT = re.compile(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', re.S)


def test_no_option_shows_a_stored_value(ui: TestClient, account_id: str) -> None:
    # Two tables may hold one value, such as a failed send and a source of
    # a lookup that failed.
    words: dict[str, set[str]] = {}
    for table in (*WORDS.values(), {p.value: provider_word(p) for p in ProviderType}):
        for stored, said in table.items():
            words.setdefault(stored, set()).add(said)
    outbox = f"/ui/accounts/{account_id}/outbox"
    walk = walked_from(ui, "/ui", outbox)
    met = set()
    for path, page in walk.pages.items():
        for name, options in SELECT.findall(page):
            if name in _RECORDS:
                continue
            for value, label in OPTION.findall(options):
                met.add(path)
                label = html.unescape(label).strip()
                assert "_" not in label, (path, value, label)
                if value in words:
                    assert label in words[value], (path, value, label)
    assert {"/ui/accounts", "/ui/sends", outbox} <= met


@pytest.mark.parametrize(
    ("field", "said"),
    [
        ("refresh_token", "sign-in at the provider"),
        ("token", "API token"),
        ("password", "password"),
    ],
)
def test_a_credential_is_named_not_shown_as_it_is_stored(
    ui: TestClient, services: Services, account_id: str, field: str, said: str
) -> None:
    services.vault.initialize()
    services.vault.store(account_id, field, SecretStr("s"))
    for path in ("/ui/accounts", f"/ui/accounts/{account_id}"):
        page = ui.get(path).text
        assert f"{said}, changed " in page, path
        assert "refresh_token" not in page


def test_every_source_and_answer_of_a_lookup_has_its_words() -> None:
    assert set(WORDS["discovery_source"]) == set(DiscoverySourceName)
    assert set(WORDS["source_outcome"]) == set(SourceOutcome)
    for kind in ("discovery_source", "source_outcome"):
        assert all(said != stored for stored, said in WORDS[kind].items())
