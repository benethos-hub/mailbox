"""The mail forms close what they read: an upload's temporary file is
closed when the answer is made, also when the form is refused before
its files are read, as a send with a time in Send at is."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData, UploadFile

from benethos_mailbox_service.web.pages.routes import compose, drafts

from ...ui_helpers import csrf_of, post

NOTE = [("attachments", ("note.txt", b"note", "text/plain"))]


def _seen(monkeypatch: pytest.MonkeyPatch, module: Any) -> list[FormData]:
    """The forms the route reads, caught where it checks a later send."""
    seen: list[FormData] = []
    check = module.refuse_a_later_send

    def catch(form: FormData) -> None:
        seen.append(form)
        check(form)

    monkeypatch.setattr(module, "refuse_a_later_send", catch)
    return seen


def _uploads(form: FormData) -> list[UploadFile]:
    files = [value for value in form.values() if isinstance(value, UploadFile)]
    assert files, "the form carried an upload"
    return files


@pytest.mark.parametrize(
    ("do", "extra", "answer"),
    [
        ("save", {}, "Draft saved."),
        ("send", {"send_at": "2099-01-01T08:00"}, "Put in outbox"),
    ],
)
def test_the_mail_form_closes_its_upload(
    ui: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    account_id: str,
    do: str,
    extra: dict[str, str],
    answer: str,
) -> None:
    seen = _seen(monkeypatch, compose)
    page = ui.post(
        f"/ui/accounts/{account_id}/compose",
        data={
            "csrf_token": csrf_of(ui.get("/ui").text),
            "to": "bob@example.org",
            "do": do,
            **extra,
        },
        files=NOTE,
    )
    assert answer in page.text
    [form] = seen
    assert all(upload.file.closed for upload in _uploads(form))


@pytest.mark.parametrize(
    ("do", "extra", "answer"),
    [
        ("save", {}, "Draft saved."),
        ("send", {"send_at": "2099-01-01T08:00"}, "Put in outbox"),
    ],
)
def test_the_draft_form_closes_its_upload(
    ui: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    account_id: str,
    do: str,
    extra: dict[str, str],
    answer: str,
) -> None:
    saved = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {"to": "bob@example.org", "subject": "Plan", "do": "save"},
    )
    draft = str(saved.url).rsplit("/", 1)[-1]
    seen = _seen(monkeypatch, drafts)
    page = ui.post(
        f"/ui/accounts/{account_id}/drafts/{draft}",
        data={
            "csrf_token": csrf_of(ui.get("/ui").text),
            "to": "bob@example.org",
            "do": do,
            **extra,
        },
        files=NOTE,
    )
    assert answer in page.text
    [form] = seen
    assert all(upload.file.closed for upload in _uploads(form))
