"""A message keeps the list it was opened from: every form of its page
carries it, so Newer and Older stay after an action, the two that take
the message away go on to the next one of the list, and a reply goes
back to it."""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import memory_of
from ...ui_helpers import post


def _hidden(page: str, form: str, name: str) -> str | None:
    """The value of the hidden field ``name`` of the form posting to
    ``form``, None without one."""
    start = page.index(f'action="{form}"')
    body = page[start : page.index("</form>", start)]
    found = re.search(rf'name="{name}" value="([^"]*)"', body)
    return html.unescape(found.group(1)) if found else None


def _links(ui: TestClient, list_url: str) -> list[str]:
    page = ui.get(list_url).text
    found = re.findall(r'href="(/ui/accounts/[^"/]+/mail/m\d\?list=[^"]+)"', page)
    return [html.unescape(link) for link in found]


def _hello_in_pages_of_two(
    services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every message a hello, the lists in pages of two."""
    from benethos_mailbox_service.web.pages import message_lists
    from benethos_mailbox_service.web.pages.routes import mail

    for at, message in enumerate(memory_of(services, account_id).messages):
        message.subject = f"Hello {at}"
    monkeypatch.setattr(mail, "PAGE_SIZE", 2)
    monkeypatch.setattr(message_lists, "PAGE_SIZE", 2)


def _walk(page: str) -> dict[str, str]:
    """The links Newer and Older of a message's page, by their word."""
    found = re.findall(r'<a class="btn small" href="([^"]+)">(Newer|Older)</a>', page)
    return {word: html.unescape(href) for href, word in found}


@pytest.fixture
def second_page(
    ui: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    """The messages of the second page of a search, opened from it."""
    _hello_in_pages_of_two(services, account_id, monkeypatch)
    first = ui.get(f"/ui/accounts/{account_id}/mail?folder=inbox&q=hello").text
    cursor = re.search(r'href="[^"]*cursor=([^"&]+)', first)
    assert cursor is not None
    listed = (
        f"/ui/accounts/{account_id}/mail?folder=inbox&q=hello&cursor={cursor.group(1)}"
    )
    links = _links(ui, html.unescape(listed))
    assert len(links) == 2
    return links


def test_an_action_on_a_message_keeps_its_list(
    ui: TestClient, second_page: list[str]
) -> None:
    opened = second_page[0]
    path = opened.split("?")[0]
    page = ui.get(opened).text
    listed = _hidden(page, f"{path}/flags", "list")
    assert listed is not None and "cursor=" in listed and "q=hello" in listed
    assert _hidden(page, f"{path}/move", "list") == listed
    marked = post(ui, f"{path}/flags", {"starred": "1", "list": listed})
    assert str(marked.url).endswith(opened.split("/ui", 1)[1])
    assert "Older</a>" in marked.text
    kept = post(ui, f"{path}/keywords", {"add": "project-x", "list": listed})
    assert "Older</a>" in kept.text


def test_a_delete_goes_on_to_the_next_message_of_the_list(
    ui: TestClient, second_page: list[str]
) -> None:
    opened, following = second_page
    path = opened.split("?")[0]
    page = ui.get(opened).text
    fields = {
        name: _hidden(page, f"{path}/delete", name)
        for name in ("back", "next", "list", "permanent")
    }
    assert fields["permanent"] == "1" and fields["next"] == following
    gone = post(ui, f"{path}/delete", {k: v for k, v in fields.items() if v})
    assert "Deleted for good." in gone.text
    assert str(gone.url).endswith(following.split("/ui", 1)[1])


def test_without_a_list_the_trash_goes_back_to_the_message_s_folder(
    ui: TestClient, services: Services, account_id: str
) -> None:
    memory_of(services, account_id).messages[0].folder_ids = ["sent"]
    message = memory_of(services, account_id).messages[0].id
    path = f"/ui/accounts/{account_id}/mail/{message}"
    page = ui.get(path).text
    assert _hidden(page, f"{path}/delete", "back") == (
        f"/ui/accounts/{account_id}/mail?folder=sent"
    )
    assert _hidden(page, f"{path}/delete", "next") is None


def test_a_reply_goes_back_to_the_message_and_its_list(
    ui: TestClient, second_page: list[str]
) -> None:
    opened = second_page[0]
    page = ui.get(opened).text
    reply = re.search(r'href="([^"]*/compose\?[^"]*action=reply&amp;list=[^"]+)"', page)
    assert reply is not None
    form = ui.get(html.unescape(reply.group(1))).text
    assert f'<a class="btn" href="{html.escape(opened)}">Cancel</a>' in form
    compose = opened.split("/mail/")[0] + "/compose"
    listed = _hidden(form, compose, "list")
    assert listed is not None
    sent = post(
        ui,
        compose,
        {
            "original": opened.split("/mail/")[1].split("?")[0],
            "action": "reply",
            "list": listed,
            "body": "Thanks.",
            "do": "send",
        },
    )
    assert "sent" in sent.text.lower()
    assert str(sent.url).endswith(opened.split("/ui", 1)[1])


# --- Mail search ----------------------------------------------------------------------


def test_a_message_from_mail_search_walks_its_hits_and_leads_back(
    ui: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _hello_in_pages_of_two(services, account_id, monkeypatch)
    links = _links(ui, "/ui/mail?q=hello")
    assert len(links) == 2 and "list=in%3Dsearch" in links[0]
    first = ui.get(links[0]).text
    # The breadcrumb reads Mail search and leads to the search.
    assert '<a href="/ui/mail?q=hello">Mail search</a>' in first
    assert '<a href="/ui/accounts">Accounts</a>' not in first
    assert _walk(first) == {"Older": links[1]}
    # At the end of the page Older is the search's next page.
    older = _walk(ui.get(links[1]).text)["Older"]
    assert older.startswith("/ui/mail?q=hello&cursor=")
    assert len(_links(ui, older)) == 2
    # An action keeps the search, and Delete for good goes to the next hit.
    message = links[0].split("?", 1)[0]
    starred = post(ui, f"{message}/flags", {"starred": "1", "list": _list_of(links[0])})
    assert str(starred.url).endswith(links[0].split("/ui", 1)[1])
    gone = _hidden(first, f"{message}/delete", "next")
    assert gone == links[1]


def _list_of(link: str) -> str:
    """The value of ``list`` of a message's link."""
    return parse_qs(urlsplit(link).query)["list"][0]
