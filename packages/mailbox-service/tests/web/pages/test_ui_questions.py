"""What a page asks before it acts, and what it does not offer where it
knows the answer (docs/mailbox-service/ui/look.md, the question before a
form)."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import ADMIN


def _form_to(page: str, action: str) -> str:
    found = re.search(rf'<form [^>]*action="{re.escape(action)}"[^>]*>', page)
    assert found, f"no form to {action}"
    return found[0]


def test_a_one_time_password_asks_while_the_user_has_a_password(
    ui: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "anna", [], [], ui_sign_in=True)
    action = f"/ui/users/{user.id}/one-time"
    first = _form_to(ui.get(f"/ui/users/{user.id}?tab=access").text, action)
    assert "data-confirm" not in first
    asyncio.run(
        services.auth.passwords.set(
            user.id, "anna", "a long passphrase", must_change=True
        )
    )
    again = _form_to(ui.get(f"/ui/users/{user.id}?tab=access").text, action)
    assert "data-confirm=\"Replace this user's password?" in again
    assert 'data-confirm-label="Make a one-time password"' in again
