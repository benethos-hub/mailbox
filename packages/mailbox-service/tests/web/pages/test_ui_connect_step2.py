"""Step 2 of Connect speaks to the person who connects: the cursor in the
password of the first card, the password before the display name, which
says what it is for, and the source of a way named under What the
sources answered, not in the head of its card."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from benethos_mailbox_service.data.models import (
    Candidate,
    Discovery,
    ProviderType,
    SourceOutcome,
    SourceReport,
)

from ...ui_helpers import post


class FoundByMx:
    """Discovery without the network: one server for a password, found
    by the source mx, which says so."""

    async def discover(self, caller: Any, email: str) -> Discovery:
        caller.require("discover_account")
        return Discovery(
            email=email,
            domain=email.rpartition("@")[2],
            candidates=[
                Candidate(
                    provider=ProviderType.IMAP,
                    name="Example Mail",
                    credential="password",
                    source="mx",
                    confirmed=True,
                    settings={"host": "imap.example.org", "port": 993},
                )
            ],
            sources=[
                SourceReport(source="mx", outcome=SourceOutcome.FOUND),
                SourceReport(source="ispdb", outcome=SourceOutcome.NOTHING),
            ],
        )


def _found(ui: TestClient) -> str:
    services = ui.app.state.services  # type: ignore[attr-defined]
    ui.app.state.services = replace(services, discovery=FoundByMx())  # type: ignore[attr-defined]
    return post(ui, "/ui/accounts/discover", {"email": "new@example.org"}).text


def test_the_cursor_stands_in_the_password_of_the_first_card(ui: TestClient) -> None:
    page = _found(ui)
    focused = re.findall(r"<input [^>]*autofocus[^>]*>", page)
    assert len(focused) == 1 and 'id="f-password-1"' in focused[0], focused


def test_the_password_comes_before_the_display_name(ui: TestClient) -> None:
    page = _found(ui)
    card = page.split("<h2>Example Mail</h2>", 1)[1]
    assert card.index('id="f-password-1"') < card.index('id="f-display_name-1"')
    assert "Optional. A name for this account in the lists here." in card


def test_the_source_stands_with_what_the_sources_answered(ui: TestClient) -> None:
    page = _found(ui)
    assert "found by" not in page
    answered = page.split("What the sources answered", 1)[1]
    assert "<th>Source</th><th>Answer</th>" in answered
    row = re.search(r"<tr><td>the domain&#39;s mail servers</td>.*?</tr>", answered)
    assert row and "found Example Mail" in row[0]
    quiet = re.search(r"<tr><td>Thunderbird&#39;s database</td>.*?</tr>", answered)
    assert quiet and "found " not in quiet[0]
