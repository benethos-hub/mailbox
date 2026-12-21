"""One head for the mail page, Drafts and Outbox: the same buttons in
the same size, each but the page itself, New message as the primary,
and an empty Drafts that says how a draft comes there."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


def _head(page: str) -> list[str]:
    actions = re.search(r'<div class="right">(.*?)</div>', page, re.S)
    assert actions, "the page has a head with actions"
    return re.findall(r'<a class="btn ([^"]*)" href="[^"]*/(\w+)"', actions[1])


@pytest.mark.parametrize(
    ("path", "buttons"),
    [
        ("mail", [("", "outbox"), ("", "drafts"), ("primary", "compose")]),
        ("drafts", [("", "outbox"), ("primary", "compose")]),
        ("outbox", [("", "drafts"), ("primary", "compose")]),
    ],
)
def test_the_three_mail_pages_share_one_head(
    ui: TestClient, account_id: str, path: str, buttons: list[tuple[str, str]]
) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/{path}").text
    assert _head(page) == buttons


def test_an_empty_drafts_says_how_a_draft_comes_there(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/drafts").text
    assert "No drafts." in page and "No messages" not in page
    assert "kept with Save in the mail form" in page
