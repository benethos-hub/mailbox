"""The mailbox service of the live setup as its administrator: a token of
one day, made in its UI with the password the setup keeps, and a client
with it whose token is revoked when the check ends."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass

import httpx
from common.admin import ui_sign_in, ui_token

from benethos_mailbox_client import SyncMailboxClient

from .settings import LIVE


def admin_token(url: str, name: str) -> str:
    """A token ``name`` of the administrator of the service at ``url``,
    for one day, made in its UI with the password the setup keeps."""
    kept = (LIVE / "secrets" / "service-admin").read_text("utf-8").strip()
    password = kept.partition(":")[2]
    with httpx.Client(base_url=url, timeout=60, follow_redirects=True) as browser:
        ui_sign_in(browser, "admin", password)
        return ui_token(browser, name, days=1)


@dataclass
class AdminToken:
    """The client of the administrator with the token a check made for it,
    revoked once: by :meth:`revoke`, or when the stack of the check closes."""

    client: SyncMailboxClient
    user_id: str
    token_id: str
    revoked: bool = False

    def revoke(self) -> None:
        """Revoke the token, unless it is already."""
        if not self.revoked:
            self.revoked = True
            self.client.revoke_token(self.user_id, self.token_id)


def admin_client(stack: ExitStack, url: str, name: str) -> AdminToken:
    """A client of the administrator of the service at ``url`` with a new
    token ``name`` of one day. ``stack`` revokes the token before it closes
    the client."""
    client = stack.enter_context(
        SyncMailboxClient(base_url=url, token=admin_token(url, name), allow_http=True)
    )
    me = client.get_me()
    mine = [t for t in client.list_tokens(me.user_id) if t.name == name]
    made = AdminToken(client, me.user_id, mine[-1].id)
    stack.callback(made.revoke)
    return made
