"""Reading mail in the configuration UI."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Address, Attachment, Folder, Grant

from ...conftest import browser_user
from ...ui_helpers import sign_in


def test_every_inbox_together(ui: TestClient, account_id: str) -> None:
    page = ui.get("/ui/mail").text
    assert "Invoice 1" in page and "Hello 4" in page
    assert f'href="/ui/accounts/{account_id}/mail/m1?list=in%3Dsearch' in page
    assert "me@example.com" in page  # the account column
    assert 'class="unread"' in page


def test_search_narrows_the_list(ui: TestClient, account_id: str) -> None:
    page = ui.get("/ui/mail", params={"q": "invoice"}).text
    assert "Invoice 1" in page and "Hello 2" not in page
    assert 'value="invoice"' in page
    unread = ui.get(f"/ui/accounts/{account_id}/mail", params={"unread": "1"}).text
    assert "Hello 0" in unread and "Hello 2" not in unread


def test_active_filters_are_chips_that_remove_themselves(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get(
        f"/ui/accounts/{account_id}/mail",
        params={"folder": "inbox", "q": "invoice", "unread": "1"},
    ).text
    chips = dict(
        (label, html.unescape(link))
        for link, label in re.findall(
            r'<a class="chip" href="([^"]+)"[^>]*>([^<]+?) <svg', page
        )
    )
    assert set(chips) == {"Search text: invoice", "unread"}
    # Removing one keeps the other and the folder, never as a chip itself.
    assert chips["unread"].endswith("?folder=inbox&q=invoice")
    assert f'href="/ui/accounts/{account_id}/mail?folder=inbox">Clear' in page
    # A flag of More filters is set: the fold is open.
    assert '<details class="fold" open>' in page


def test_the_mail_of_every_account_filters_by_account_and_folder(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get("/ui/mail", params={"account": account_id, "folder": "sent"}).text
    assert "Folder: sent" in page and "Accounts: me@example.com" in page
    assert '<option value="">inbox</option>' in page


def test_a_message_leads_back_to_its_list(ui: TestClient, account_id: str) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/mail/m1").text
    # The breadcrumb is the way back, to the folder the message is in.
    assert '<a href="/ui/accounts">Accounts</a>' in page
    assert f'href="/ui/accounts/{account_id}/mail?folder=inbox">' in page
    assert "Back to the list" not in page


def test_a_bad_search_is_named_not_run(ui: TestClient) -> None:
    page = ui.get("/ui/mail", params={"after": "someday"})
    assert page.status_code == 200
    assert "After: write a date." in page.text


def test_paging_carries_the_query(
    ui: TestClient, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.web.pages.routes import mail

    monkeypatch.setattr(mail, "PAGE_SIZE", 2)
    first = ui.get(f"/ui/accounts/{account_id}/mail", params={"folder": "inbox"}).text
    assert "Hello 0" in first and "Hello 2" not in first
    assert "Newest" not in first
    older = re.search(r'href="([^"]*cursor=[^"]*)">Older', first)
    assert older is not None
    link = html.unescape(older.group(1))
    assert "folder=inbox" in link
    second = ui.get(link).text
    assert "Hello 2" in second and "Hello 0" not in second
    assert "Newest" in second


def test_folders_as_a_tree(ui: TestClient, account_id: str, services: Services) -> None:
    adapter = services.adapters.get(account_id)
    adapter.folders.append(Folder(id="projects", name="Projects"))
    adapter.folders.append(Folder(id="projects/a", name="A", parent_id="projects"))
    whole = ui.get(f"/ui/accounts/{account_id}/mail").text
    page = whole[whole.index("<main ") :]
    assert page.index(">Inbox<") < page.index(">Projects<") < page.index(">A<")
    assert 'class="depth-1"' in page
    assert (
        ui.get(f"/ui/accounts/{account_id}/mail", params={"folder": "nope"}).status_code
        == 404
    )


def test_a_message_is_shown_as_text(
    ui: TestClient, account_id: str, services: Services
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[2].text_body = "<script>alert(1)</script> hi"
    page = ui.get(f"/ui/accounts/{account_id}/mail/m2").text
    assert "Hello 2" in page and "Alice &lt;alice@example.com&gt;" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; hi" in page
    assert "<script>alert" not in page
    assert "Download original" in page


def test_an_html_only_message_is_shown_as_its_text(
    ui: TestClient, account_id: str, services: Services
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[3].text_body = None
    adapter.messages[
        3
    ].html_body = '<p>Dear <b>you</b></p><img src="https://tracker.example/p.gif">'
    page = ui.get(f"/ui/accounts/{account_id}/mail/m3").text
    assert "Written as HTML, shown here as text." in page
    assert "Dear you" in page
    assert "tracker.example" not in page


def test_a_text_body_of_white_space_shows_the_html_as_text(
    ui: TestClient, account_id: str, services: Services
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[3].text_body = " \r\n "
    adapter.messages[3].html_body = "<p>Dear <b>you</b></p>"
    page = ui.get(f"/ui/accounts/{account_id}/mail/m3").text
    assert "Written as HTML, shown here as text." in page
    assert "Dear you" in page


def test_attachments_and_the_original_are_downloads(
    ui: TestClient, account_id: str, services: Services
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[0].attachments.append(
        Attachment(id="att_0", filename="page.html", content_type="text/html", size=5)
    )
    adapter.attachment_data[("m0", "att_0")] = b"<b>x"
    page = ui.get(f"/ui/accounts/{account_id}/mail/m0").text
    assert "page.html" in page and "text/html" in page
    got = ui.get(f"/ui/accounts/{account_id}/mail/m0/attachments/att_0")
    assert got.content == b"<b>x"
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment;")
    raw = ui.get(f"/ui/accounts/{account_id}/mail/m0/raw")
    assert raw.headers["content-disposition"] == "attachment; filename*=UTF-8''m0.eml"


def test_a_reader_without_attachments_sees_no_download(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(
            services,
            Grant(
                accounts=[account_id],
                allow=["list_accounts", "get_account", "list_messages", "get_message"],
            ),
        ),
    )
    page = app_client.get(f"/ui/accounts/{account_id}/mail/m1").text
    assert "Hello" in page or "Invoice" in page
    assert "Download original" not in page
    assert app_client.get(f"/ui/accounts/{account_id}/mail/m1/raw").status_code == 403


def test_the_account_page_links_its_mail(ui: TestClient, account_id: str) -> None:
    page = ui.get(f"/ui/accounts/{account_id}").text
    assert f'href="/ui/accounts/{account_id}/mail"' in page
    assert 'href="/ui/mail"' in page  # the sidebar


def test_the_pager_stands_above_and_below_the_mail_lists(
    ui: TestClient, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.web.pages.routes import mail

    monkeypatch.setattr(mail, "PAGE_SIZE", 2)
    for url in (f"/ui/accounts/{account_id}/mail", "/ui/mail"):
        page = ui.get(url).text
        older = [
            m.start() for m in re.finditer(r'href="[^"]*cursor=[^"]*">Older</a>', page)
        ]
        assert len(older) == 2, url
        assert older[0] < page.index('<table class="mail-table">') < older[1], url


def test_an_unread_mail_has_a_dot_and_a_heavy_sender(
    ui: TestClient, services: Services, account_id: str
) -> None:
    adapter = services.adapters.get(account_id)
    unread = {m.id for m in adapter.messages if m.unread}
    assert unread and len(unread) < len(adapter.messages)
    page = ui.get(f"/ui/accounts/{account_id}/mail").text
    rows = re.findall(r'<tr class="(unread)?">(.*?)</tr>', page, re.S)
    for marked, row in rows:
        dot = (
            '<span class="unread-dot" aria-hidden="true" title="Unread"></span>' in row
        )
        assert dot == bool(marked) == ('<span class="sr">unread: </span>' in row)
        assert '<td class="who" title=' in row
    assert any(marked for marked, _ in rows) and not all(marked for marked, _ in rows)


def test_a_mail_row_names_the_sender_and_keeps_to_two_lines(
    ui: TestClient, services: Services, account_id: str
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.messages[0].sender = Address(email="bob@example.org")
    adapter.messages[1].snippet = "a long first line of the text " * 8
    page = ui.get(f"/ui/accounts/{account_id}/mail").text
    named = 'title="Alice &lt;alice@example.com&gt;"><span class="line">Alice</span>'
    assert f'<td class="who" {named}' in page
    bare = 'title="bob@example.org"><span class="line">bob@example.org</span>'
    assert f'<td class="who" {bare}' in page
    assert '<span class="sub line">' in page
    assert '<td class="date" title=' in page


MARKED = 'class="active" aria-current="page">'


@pytest.mark.parametrize("below", ["mail", "mail/m1", "compose", "drafts", "outbox"])
def test_the_pages_of_one_account_belong_to_accounts(
    ui: TestClient, account_id: str, below: str
) -> None:
    response = ui.get(f"/ui/accounts/{account_id}/{below}")
    assert response.status_code == 200
    page = response.text
    assert f'<a href="/ui/accounts" {MARKED}' in page
    assert f'<a href="/ui/mail" {MARKED}' not in page
    crumbs = page.index('<a href="/ui/accounts">Accounts</a>')
    assert page.index("me@example.com", crumbs) > crumbs


def test_mail_search_keeps_its_own_entry(ui: TestClient) -> None:
    page = ui.get("/ui/mail").text
    assert f'<a href="/ui/mail" {MARKED}' in page
    assert f'<a href="/ui/accounts" {MARKED}' not in page


def _neighbours(page: str) -> dict[str, str]:
    """The links Newer and Older of a message's page, by their word."""
    head = page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
    found = re.findall(r'<a class="btn" href="([^"]+)">(Newer|Older)</a>', head)
    return {word: html.unescape(href) for href, word in found}


def _listed(ui: TestClient, list_url: str) -> dict[str, str]:
    """The message links of a list page, by message id."""
    page = ui.get(list_url).text
    links = re.findall(r'href="(/ui/accounts/[^"/]+/mail/(m\d)\?list=[^"]+)"', page)
    return {message: html.unescape(href) for href, message in links}


def test_a_message_opened_from_its_list_links_its_neighbours(
    ui: TestClient, account_id: str
) -> None:
    links = _listed(ui, f"/ui/accounts/{account_id}/mail?folder=inbox")
    order = list(links)
    assert len(order) == 5
    middle = _neighbours(ui.get(links[order[2]]).text)
    assert set(middle) == {"Newer", "Older"}
    assert f"/mail/{order[1]}?list=" in middle["Newer"]
    assert f"/mail/{order[3]}?list=" in middle["Older"]
    first = _neighbours(ui.get(links[order[0]]).text)
    assert set(first) == {"Older"} and f"/mail/{order[1]}?list=" in first["Older"]
    assert set(_neighbours(ui.get(links[order[-1]]).text)) == {"Newer"}
    alone = ui.get(f"/ui/accounts/{account_id}/mail/{order[2]}").text
    assert _neighbours(alone) == {}


def test_older_at_the_end_of_a_page_is_the_lists_next_page(
    ui: TestClient, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.web.pages import message_lists
    from benethos_mailbox_service.web.pages.routes import mail

    monkeypatch.setattr(mail, "PAGE_SIZE", 2)
    monkeypatch.setattr(message_lists, "PAGE_SIZE", 2)
    # The search goes along: only the two unread, on one page.
    unread = list(_listed(ui, f"/ui/accounts/{account_id}/mail?unread=1").items())
    assert len(unread) == 2
    assert set(_neighbours(ui.get(unread[-1][1]).text)) == {"Newer"}
    links = _listed(ui, f"/ui/accounts/{account_id}/mail?folder=inbox")
    [_, (_, second)] = links.items()
    edge = _neighbours(ui.get(second).text)
    assert edge["Older"].startswith(f"/ui/accounts/{account_id}/mail?folder=inbox")
    assert "cursor=" in edge["Older"]
    following = _listed(ui, edge["Older"])
    assert len(following) == 2 and not set(following) & set(links)


def test_the_neighbours_cost_one_call_of_the_list(
    ui: TestClient, services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    links = _listed(ui, f"/ui/accounts/{account_id}/mail?folder=inbox")
    calls: list[str | None] = []
    original = services.mailbox.list_messages

    async def counted(*args: object, **kwargs: object) -> object:
        calls.append(str(kwargs.get("cursor")))
        return await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(services.mailbox, "list_messages", counted)
    ui.get(next(iter(links.values())))
    assert len(calls) == 1
    calls.clear()
    ui.get(f"/ui/accounts/{account_id}/mail/m1")
    assert calls == []


def test_the_two_mail_lists_alone_stack_on_a_phone(
    ui: TestClient, account_id: str
) -> None:
    mail = ui.get(f"/ui/accounts/{account_id}/mail").text
    assert mail.count('<table class="mail-table">') == 1
    assert '<td class="who"' in mail and '<td class="date"' in mail
    assert "mail-table" not in ui.get("/ui/users").text


def test_the_head_of_a_message_deletes_apart_and_replies_at_the_right(
    ui: TestClient, account_id: str
) -> None:
    links = _listed(ui, f"/ui/accounts/{account_id}/mail?folder=inbox")
    page = ui.get(links["m1"]).text
    head = page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
    # The memory account has no trash: Delete for good is the one delete.
    order = [
        'aria-label="Delete for good"',
        'class="head-gap"',
        ">Newer</a>",
        ">Older</a>",
        'aria-label="Reply to all"',
    ]
    at = [head.find(mark) for mark in order]
    assert -1 not in at, (at, head)
    assert at == sorted(at), at
    # Reply, the primary, is the last of the head.
    assert head.rindex('class="btn primary"') > head.rindex('aria-label="Move"')
    assert "Reply" in head[head.rindex('class="btn primary"') :]
    # Newer and Older left the card, the id ends the facts with a copy.
    card = page.split('<section class="card">', 1)[1].split("</section>", 1)[0]
    assert ">Newer<" not in card and ">Older<" not in card
    facts = card.split("</dl>", 1)[0]
    assert facts.rindex("<dt>") == facts.index("<dt>Id</dt>")
    assert '<code id="message-id">m1</code>' in facts
    assert 'data-copy="message-id"' in facts
