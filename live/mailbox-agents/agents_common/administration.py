"""The mailbox service of the live setup as its administrator: a token of
one day, made in its UI with the password the setup keeps."""

from __future__ import annotations

import httpx
from common.admin import ui_sign_in, ui_token

from .settings import LIVE


def admin_token(url: str, name: str) -> str:
    """A token ``name`` of the administrator of the service at ``url``,
    for one day, made in its UI with the password the setup keeps."""
    kept = (LIVE / "secrets" / "service-admin").read_text("utf-8").strip()
    password = kept.partition(":")[2]
    with httpx.Client(base_url=url, timeout=60, follow_redirects=True) as browser:
        ui_sign_in(browser, "admin", password)
        return ui_token(browser, name, days=1)
