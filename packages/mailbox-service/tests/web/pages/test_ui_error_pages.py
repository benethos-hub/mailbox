"""The error pages of the configuration UI speak to the person (UI 4.7)."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import benethos_mailbox_service
from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.web.pages.refusals import KINDS, error_words

from ...conftest import ADMIN, browser_user
from ...ui_helpers import sign_in

READER = Grant(accounts=["*"], allow=["mail.read"])


def _said(page: str) -> tuple[str, str, list[str]]:
    """The heading, the sentence and the small text of an error page."""
    heading = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    sentence = re.search(r'class="notice err"[^>]*>(.*?)</div>', page, re.S)
    assert heading is not None and sentence is not None
    small = re.findall(r'<p class="faint mono">(.*?)</p>', page, re.S)
    return (
        html.unescape(heading[1]).strip(),
        html.unescape(sentence[1]).strip(),
        [html.unescape(s) for s in small],
    )


@pytest.fixture
def reader(app_client: TestClient, services: Services) -> TestClient:
    """A browser signed in as a user with one role, that reads mail."""
    services.roles.create_role(ADMIN, "readers", [READER])
    sign_in(app_client, *browser_user(services, roles=["readers"]))
    return app_client


def test_a_page_without_the_right_says_which_right(reader: TestClient) -> None:
    page = reader.get("/ui/users")
    assert page.status_code == 403
    assert _said(page.text) == (
        "Not allowed",
        "You may not open this page. It needs the right to list users.",
        ["missing right: list_users"],
    )
    assert 'href="/ui"' in page.text


def test_a_record_that_is_gone_is_a_sentence(ui: TestClient) -> None:
    page = ui.get("/ui/users/usr_0000")
    assert page.status_code == 404
    assert _said(page.text) == (
        "Not found",
        "This user does not exist, or no longer.",
        ["user usr_0000 not found"],
    )


def test_a_name_with_a_space_stays_out_of_the_kind(
    ui: TestClient, services: Services
) -> None:
    page = ui.get("/ui/roles/mail readers")
    assert page.status_code == 404
    assert _said(page.text) == (
        "Not found",
        "This role does not exist, or no longer.",
        ["role mail readers not found"],
    )
    words = error_words(404, "outbox job job_1 not found", True)
    assert words.sentence == "This outbox job does not exist, or no longer."
    # A kind the service never names is the text itself, as a sentence.
    other = error_words(404, "connected app not found", True)
    assert (other.sentence, other.detail) == ("connected app not found.", None)


# Where the code names the kind of a record that is not found.
_NAMED = (
    re.compile(r'\bmissing\(\s*"([a-z ]+)"'),
    re.compile(r'\bTable\("([a-z ]+)"\)'),
    re.compile(r'\bset_error\(\w+, "([a-z ]+)"\)'),
    re.compile(r'(?:SqlRows|__init__)\(\s*(?:db, \w+, )?"([a-z ]+)"'),
)


def test_the_kinds_are_those_the_code_names() -> None:
    source = Path(benethos_mailbox_service.__file__).parent
    named: set[str] = {"message"}  # errors.missing_message
    for path in source.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in _NAMED:
            named |= set(pattern.findall(text))
    named.discard("authorization pending")  # an OAuth answer, no record
    named.discard("the service holds no master key")  # a message, no record
    assert named == set(KINDS)


def test_an_unknown_address_is_a_sentence(ui: TestClient) -> None:
    page = ui.get("/ui/nowhere")
    assert page.status_code == 404
    assert _said(page.text) == ("Not found", "There is no page at this address.", [])
    assert ">Back to the overview</a>" in page.text


def test_a_change_without_the_right_says_do_this() -> None:
    words = error_words(403, "missing right: update_user on account acc_1", False)
    assert words.sentence == (
        "You may not do this. It needs the right to update user on this account."
    )
    # Any other text only becomes a sentence, with nothing small under it.
    other = error_words(409, "the outbox is busy", True)
    assert (other.title, other.sentence, other.detail) == (
        "Conflict",
        "The outbox is busy.",
        None,
    )


def test_a_list_that_cannot_go_on_says_to_open_it_again(ui: TestClient) -> None:
    """The page of a tab left open for days, or of before a restart."""
    answer = ui.get("/ui/mail", params={"cursor": "x_gone"})
    assert answer.status_code == 400
    assert "This list cannot be continued from here any more." in answer.text
    assert "invalid cursor" in answer.text
