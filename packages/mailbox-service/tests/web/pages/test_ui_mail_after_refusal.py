"""The mail pages after something was refused: the links of the page lead
where they always do, a tick stays, the files of a saved draft are there,
and a batch says in the page's words what it could not do."""

from __future__ import annotations

import html
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Folder, Grant
from benethos_mailbox_service.web.pages.routes import mail as mail_routes
from benethos_mailbox_service.web.pages.routes.mail import _counted

from ...conftest import browser_user, memory_of
from ...ui_helpers import csrf_of, post, sign_in


def _notices(page: str) -> list[str]:
    found = re.findall(r'<div class="notice (err|ok)" role="\w+">(.*?)</div>', page)
    return [f"{kind}: {html.unescape(said)}" for kind, said in found]


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("folders", {"name": "a*b"}),
        ("folders/change", {"folder": "projects", "name": "a*b", "was_name": "x"}),
    ],
)
def test_the_links_after_a_refused_folder_form_lead_to_the_mail(
    ui: TestClient, account_id: str, path: str, fields: dict[str, str]
) -> None:
    made = post(ui, f"/ui/accounts/{account_id}/folders", {"name": "projects"})
    if path == "folders/change":
        shown = re.search(r"folder=([^&\"]+)", str(made.url))
        assert shown is not None
        fields = {**fields, "folder": shown[1]}
    refused = post(ui, f"/ui/accounts/{account_id}/{path}", fields)
    assert refused.status_code == 400
    page = refused.text
    assert len(re.findall(r'aria-invalid="true"', page)) == 1
    mail = f"/ui/accounts/{account_id}/mail"
    folders = page.split('<nav aria-label="Folders">', 1)[1].split("</nav>", 1)[0]
    links = [html.unescape(href) for href in re.findall(r'<a href="([^"]+)"', folders)]
    assert links and all(link.startswith(f"{mail}?folder=") for link in links)
    for link in links:
        assert ui.get(link).status_code == 200, link
    assert f'<form class="filter-bar" method="get" action="{mail}"' in page


def test_older_after_a_refused_folder_form_stays_in_its_folder(
    ui: TestClient, services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mail_routes, "PAGE_SIZE", 2)
    memory = memory_of(services, account_id)
    memory.folders.append(Folder(id="projects", name="Projects"))
    for message in memory.messages[:3]:
        message.folder_ids = ["projects"]
    subjects = [m.subject for m in memory.messages[:3]]
    refused = post(
        ui, f"/ui/accounts/{account_id}/folders", {"name": "a*b", "shown": "projects"}
    )
    assert refused.status_code == 400
    older = re.search(r'href="([^"]*cursor=[^"]*)">Older', refused.text)
    assert older is not None
    page = ui.get(html.unescape(older[1]))
    assert page.status_code == 200 and "Projects" in page.text
    assert subjects[2] and subjects[2] in page.text


def _draft_with_file(client: TestClient, account_id: str) -> tuple[str, str]:
    """A draft with plan.txt: its page and the id of the file."""
    page = client.get(f"/ui/accounts/{account_id}/compose").text
    saved = client.post(
        f"/ui/accounts/{account_id}/compose",
        data={"csrf_token": csrf_of(page), "subject": "With file", "do": "save"},
        files=[("attachments", ("plan.txt", b"plan", "text/plain"))],
    )
    found = re.search(r'name="drop" value="([^"]+)"', saved.text)
    assert found is not None
    return saved.url.path, found[1]


def test_a_refused_draft_keeps_the_tick_that_removes_a_file(
    ui: TestClient, services: Services, account_id: str
) -> None:
    url, file = _draft_with_file(ui, account_id)
    fields = {"to": "no address", "text": "x", "drop": file, "do": "send"}
    refused = post(ui, url, fields)
    assert f'name="drop" value="{file}" checked' in refused.text
    assert 'aria-invalid="true" aria-describedby="e-to"' in refused.text
    # Sent as the page shows it, without the file.
    sent = post(ui, url, {**fields, "to": "bob@example.org"})
    assert "Sent." in sent.text
    [(_, _, raw)] = memory_of(services, account_id).outbox
    assert b"plan.txt" not in raw


def _send_with_file(
    client: TestClient, url: str, to: str, **more: str
) -> httpx.Response:
    page = client.get(url).text
    return client.post(
        url,
        data={"csrf_token": csrf_of(page), "to": to, "text": "x", "do": "send", **more},
        files=[("attachments", ("new.txt", b"new", "text/plain"))],
    )


def test_a_send_refused_after_the_save_shows_the_draft_as_saved(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    allow = ["mail.read", "drafts", "send"]
    grant = Grant(accounts=[account_id], allow=allow, recipients=["*@example.org"])
    sign_in(app_client, *browser_user(services, grant))
    url, file = _draft_with_file(app_client, account_id)
    refused = _send_with_file(app_client, url, "eve@elsewhere.example", drop=file)
    assert refused.status_code == 403
    # The new file is there once, the one taken out is gone, and nothing
    # asks for a file again.
    assert refused.text.count("new.txt") == 1
    assert "plan.txt" not in refused.text
    assert "must be chosen again" not in refused.text
    form = re.search(
        r'enctype="multipart/form-data"[^>]*action="([^"]+)"', refused.text
    )
    assert form is not None
    sent = post(
        app_client, form[1], {"to": "bob@example.org", "text": "x", "do": "send"}
    )
    assert "Sent." in sent.text
    [(_, _, raw)] = memory_of(services, account_id).outbox
    assert raw.count(b"new.txt") == 1 and b"plan.txt" not in raw


def _with_file(
    client: TestClient, url: str, do: str, name: str, kind: str
) -> httpx.Response:
    page = client.get(url).text
    key = re.search(r'name="idempotency_key" value="([^"]+)"', page)
    assert key is not None
    return client.post(
        url,
        data={
            "csrf_token": csrf_of(page),
            "idempotency_key": key[1],
            "to": "bob@example.org",
            "text": "typed words",
            "do": do,
        },
        files=[("attachments", (name, b"new", kind))],
    )


@pytest.mark.parametrize("where", ["new", "stored"])
@pytest.mark.parametrize("do", ["save", "send", "queue"])
def test_a_file_with_a_name_too_long_leaves_what_was_typed(
    ui: TestClient, services: Services, account_id: str, where: str, do: str
) -> None:
    url = f"/ui/accounts/{account_id}/compose"
    if where == "stored":
        url, _ = _draft_with_file(ui, account_id)
    memory = memory_of(services, account_id)
    held = [m.model_dump() for m in memory.messages]
    refused = _with_file(ui, url, do, "n" * 201, "text/plain")
    assert refused.status_code == 400
    assert "typed words" in refused.text and "bob@example.org" in refused.text
    assert "Name of an attached file: write at most 200 characters" in refused.text
    assert re.search(r'id="f-attachments"[^>]*aria-invalid="true"', refused.text)
    assert [m.model_dump() for m in memory.messages] == held and not memory.outbox
    assert _with_file(ui, url, do, "n" * 200, "text/plain").status_code == 200


@pytest.mark.parametrize(
    ("kind", "sent"),
    [
        ("text/plain; charset=utf-8", b"text/plain"),
        ("text", b"application/octet-stream"),
        ("text/x!y", b"application/octet-stream"),
    ],
)
def test_the_type_a_browser_names_refuses_no_file(
    ui: TestClient, services: Services, account_id: str, kind: str, sent: bytes
) -> None:
    url = f"/ui/accounts/{account_id}/compose"
    assert "Sent." in _with_file(ui, url, "send", "new.bin", kind).text
    [(_, _, raw)] = memory_of(services, account_id).outbox
    part = raw.partition(b"new.bin")[0].rpartition(b"Content-Type: ")[2]
    assert part.startswith(sent)


def test_a_file_of_a_mail_never_saved_is_asked_for_again(
    ui: TestClient, account_id: str
) -> None:
    page = _send_with_file(ui, f"/ui/accounts/{account_id}/compose", "no address")
    assert "Files chosen before must be chosen again." in page.text


def test_a_batch_that_failed_names_no_id_and_no_success(
    ui: TestClient, account_id: str
) -> None:
    url = f"/ui/accounts/{account_id}/mail/batch"
    page = post(ui, url, {"ids": ["gone1", "gone2"], "action": "read"}).text
    assert _notices(page) == [
        "err: 2 messages not marked read. This message does not exist, or no longer."
    ]
    page = post(ui, url, {"ids": ["m1", "gone1"], "action": "read"}).text
    assert _notices(page) == [
        "err: 1 message not marked read. This message does not exist, or no longer.",
        "ok: 1 message marked read.",
    ]


def test_one_message_is_counted_as_one() -> None:
    inbox = Folder(id="inbox", name="Inbox", total=1, unread=1)
    assert _counted(inbox) == "Inbox · 1 message, 1 unread"
    assert _counted(inbox.model_copy(update={"total": 2})).startswith("Inbox · 2 mess")
