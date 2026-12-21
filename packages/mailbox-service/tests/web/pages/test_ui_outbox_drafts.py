"""Drafts and the outbox name each other: a draft that waits in the
outbox carries a tag with its time in Drafts and in its folder, and a
notice in its form, and the outbox names each send by the subject of
its draft, which it links."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from ...ui_helpers import post, queue_mail


def test_drafts_and_the_outbox_name_each_other(ui: TestClient, account_id: str) -> None:
    outbox = queue_mail(ui, account_id, subject="Plans")
    link = re.search(
        rf'<a href="/ui/accounts/{account_id}/drafts/([^"]+)">Plans</a>', outbox
    )
    assert link, "the outbox names the send by its draft"
    draft = link[1]
    drafts = ui.get(f"/ui/accounts/{account_id}/drafts").text
    assert "in the outbox, due " in drafts
    folder = ui.get(f"/ui/accounts/{account_id}/mail?folder=drafts").text
    assert "in the outbox, due " in folder
    form = ui.get(f"/ui/accounts/{account_id}/drafts/{draft}").text
    assert "This draft waits in the" in form
    assert f'href="/ui/accounts/{account_id}/outbox">outbox</a>' in form


def test_a_draft_not_in_the_outbox_carries_no_tag(
    ui: TestClient, account_id: str
) -> None:
    saved = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {"to": "bob@example.org", "subject": "Plain", "do": "save"},
    )
    assert "This draft waits" not in saved.text
    assert "in the outbox" not in ui.get(f"/ui/accounts/{account_id}/drafts").text
