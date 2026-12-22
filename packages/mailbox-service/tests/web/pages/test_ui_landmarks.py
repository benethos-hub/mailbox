"""Every page has one h1 and one main, and a page of the layout starts
with a link to its content (docs/mailbox-service/UI.md 8)."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import browser_admin
from ...ui_helpers import sign_in


def _once(page: str, tag: str) -> bool:
    return len(re.findall(rf"<{tag}[ >]", page)) == 1


def test_a_page_of_the_layout_starts_with_a_skip_link(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    for path in ("/ui", "/ui/accounts", "/ui/settings", "/ui/users"):
        page = app_client.get(path).text
        body = page.split("<body", 1)[1]
        first = body.split(">", 1)[1].lstrip()
        assert first.startswith('<a class="skip" href="#content">'), path
        assert '<main id="content" tabindex="-1">' in page, path
        assert _once(page, "h1") and _once(page, "main"), path


def test_the_sign_in_page_has_its_h1_in_a_main(app_client: TestClient) -> None:
    page = app_client.get("/ui/login").text
    assert '<main class="signin">' in page
    assert "<header><h1>Sign in</h1></header>" in page
    assert _once(page, "h1") and _once(page, "main")
