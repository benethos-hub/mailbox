"""The own page of a user with a second factor, whatever else the user
may do: its first tab holds the password, whose dialog asks the second
step by the methods handed to it, also where the addresses, which ask a
step of their own, are not the user's to change."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from jinja2 import meta, nodes

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.secrets import KeyProvider
from benethos_mailbox_service.web.pages.templates import templates

from ...conftest import Grant, browser_user
from ...ui_helpers import try_sign_in
from .factor_page_helpers import code_form, user_named, with_factor

DIALOG = '<dialog class="ask form-dialog" id="change-password"'


@pytest.mark.parametrize("tab", ["", "?tab=settings"])
@pytest.mark.parametrize("service", [[], ["users.read"], ["attach.own"]])
def test_the_own_page_opens_with_a_second_factor(
    master_key: KeyProvider,
    app_client: TestClient,
    services: Services,
    service: list[str],
    tab: str,
) -> None:
    services.vault.initialize()
    reads = Grant(accounts=["*"], allow=["mail.read"])
    name, password = browser_user(services, reads, service=service)
    _, codes = with_factor(services, name)
    try_sign_in(app_client, name, password)
    code_form(app_client, codes[0])
    page = app_client.get(f"/ui/users/{user_named(services, name).id}{tab}")
    assert page.status_code == 200
    dialog = page.text.split(DIALOG, 1)[1].split("</dialog>", 1)[0]
    assert "data-ways" in dialog and 'id="f-change-password-totp"' in dialog


def test_a_macro_reads_every_parameter_it_takes() -> None:
    """One it leaves unread is a value the caller believes to have handed
    over, while the macro takes another from the page. And no component
    takes the methods of a second step from the page: it may hold two."""
    env = templates.env
    assert env.loader is not None
    unread, macros = [], 0
    for name in env.loader.list_templates():
        if not name.endswith(".html"):
            continue
        source = env.loader.get_source(env, name)[0]
        tree = env.parse(source)
        for macro in tree.find_all(nodes.Macro):
            macros += 1
            read = {
                found.name
                for part in [*macro.body, *macro.defaults]
                for found in [
                    *part.find_all(nodes.Name),
                    *([part] if isinstance(part, nodes.Name) else []),
                ]
                if found.ctx == "load"
            }
            unread += [
                f"{name} {macro.name}({arg.name})"
                for arg in macro.args
                if arg.name not in read
            ]
        if name.startswith("components/"):
            assert "ways" not in meta.find_undeclared_variables(tree), name
    assert macros > 50
    assert unread == []
