"""The eye beside every password field of the UI: one part, the macro
``show_button``, an icon button that shows what was typed and hides it
again (docs/mailbox-service/ui/pages.md 4.7)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import ADMIN
from .page_walk_helpers import walked_from

pytestmark = pytest.mark.usefixtures("master_key")

FIELD = re.compile(r'<input id="([\w-]+)"[^>]*type="password"')
EYE = re.compile(
    r'<button class="icon-btn" type="button" data-reveal="([\w-]+)" '
    r'aria-pressed="false" aria-controls="\1" aria-label="([^"]+)" title="\2">'
    r'<svg[^>]*><use href="/ui/static/img/icons.svg#eye"></use></svg>'
    r'<svg[^>]*><use href="/ui/static/img/icons.svg#eye-slash"></use></svg>'
    r"</button>"
)


def _fields_and_eyes(page: str) -> tuple[list[str], list[str]]:
    return FIELD.findall(page), [target for target, _ in EYE.findall(page)]


def test_every_password_field_has_its_eye(
    ui: TestClient, services: Services, account_id: str
) -> None:
    person = services.users.create_user(ADMIN, "person", [], [], ui_sign_in=True)
    pages = {
        "/ui/password",
        f"/ui/users/{person.id}?tab=access",
        f"/ui/accounts/{account_id}",
        "/ui/settings?open=all",
        "/ui/second-factor",
        "/ui/recovery-key",
    }
    walk = walked_from(ui, "/ui", *pages)
    with_a_field = set()
    for path, page in walk.pages.items():
        fields, eyes = _fields_and_eyes(page)
        assert eyes == fields, path
        assert page.count('type="password"') == len(fields), path
        if fields:
            with_a_field.add(path)
    assert pages <= with_a_field
    ui.cookies.clear()
    assert _fields_and_eyes(ui.get("/ui/login").text) == (
        ["f-password"],
        ["f-password"],
    )


def test_the_sign_in_page_loads_the_eye_s_script(ui: TestClient) -> None:
    ui.cookies.clear()
    page = ui.get("/ui/login").text
    assert '<script src="/ui/static/js/reveal.js" defer></script>' in page
    assert ui.get("/ui/static/js/reveal.js").status_code == 200
