"""The live checks held to the pages they read: what a check looks for
on a page is taken from a page the service renders, not written by
hand. A list hands itself on to a message's page in ``?list=``, and the
live check of the UI found no message for eight days after that came,
while every offline test stayed green."""

from __future__ import annotations

import asyncio
import importlib.util
import re
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    Address,
    Folder,
    FolderRole,
    Message,
    ProviderType,
)
from benethos_mailbox_service.data.providers import (
    CredentialReader,
    ProviderSettings,
    Reads,
    build_provider,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.data.secrets import PasswordHasher, Scrypt
from benethos_mailbox_service.domain.rights import ADMIN_SERVICE
from benethos_mailbox_service.domain.rights.access import Access

from .repository_helpers import ROOT

# The service's own access, to make the records a test starts from.
ADMIN_ACCESS = Access("usr_guard", "guard", [], service=ADMIN_SERVICE)

LIVE = ROOT / "live"
UI_MAIL = LIVE / "mailbox-service" / "service_common" / "ui_mail.py"
# Cheap password hashes for the tests.
CHEAP = PasswordHasher(Scrypt(log_n=4, r=1, p=1))
# An id in the form the service gives a message of an IMAP account.
MESSAGE = "msg_" + secrets.token_hex(8)
SUBJECT = "A mail of the guard"


@pytest.fixture(autouse=True)
def _live_common(monkeypatch: pytest.MonkeyPatch) -> None:
    """``live/common`` importable as ``common``, as in the development
    environment, also where the dev group is not installed."""
    monkeypatch.syspath_prepend(str(LIVE))


def _ui_mail() -> Any:
    """``service_common/ui_mail.py`` as a module: its folder is not
    installed."""
    return _script(UI_MAIL, "live_ui_mail")


def _script(path: Path, name: str) -> Any:
    """A live script or a module of its own as a module."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _listed(fragment: str) -> list[str]:
    """The words a fragment of a page shows between its tags."""
    return re.findall(r">\s*([^<>\s]+)\s*<", fragment)


@pytest.fixture
def admin(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str, Services]:
    """A service in memory with its keys, its first user signed in, with
    its password."""
    from benethos_mailbox_service.data.secrets import cipher, encode_recovery

    monkeypatch.setenv("MAILBOX_SERVICE_MASTER_KEY", encode_recovery(cipher.new_key()))
    settings = Settings(storage="memory", sync_interval=0)
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    browser, password = _admin_in(settings, services)
    return browser, password, services


@pytest.fixture
def signed_in() -> tuple[TestClient, str]:
    """A service in memory with one account holding one message, and a
    browser signed in to it the way the live check signs in."""
    message = Message(
        id=MESSAGE,
        folder_ids=["inbox"],
        subject=SUBJECT,
        sender=Address(email="alice@example.org"),
        to=[Address(email="me@example.org")],
        date=datetime(2026, 12, 1, tzinfo=UTC),
        # It quotes a message itself.
        text_body="body\n\nOn Monday Bob wrote:\n> earlier",
    )

    def factory(
        kind: ProviderType, settings: ProviderSettings, credentials: CredentialReader
    ) -> Reads:
        if kind is ProviderType.MEMORY:
            held = MemoryProvider(messages=[message])
            held.folders.append(Folder(id="trash", name="T", role=FolderRole.TRASH))
            return held
        return build_provider(kind, settings, credentials)

    settings = Settings(storage="memory")
    services = build_services(settings, provider_factory=factory, password_hasher=CHEAP)
    admin = Access("usr_guard", "guard", [], service=ADMIN_SERVICE)
    account = asyncio.run(
        services.accounts.create(admin, ProviderType.MEMORY, "me@example.org")
    )
    return _admin_in(settings, services)[0], f"/ui/accounts/{account.id}"


def _admin_in(settings: Settings, services: Services) -> tuple[TestClient, str]:
    """A browser signed in as the first user, the way the live check signs
    in: the one-time password, then one of its own, and that password."""
    made = asyncio.run(services.users.create_admin("admin"))
    browser = TestClient(create_app(settings, services))
    from common.admin import csrf_of, ui_sign_in

    asked = ui_sign_in(browser, "admin", made.password)
    own = secrets.token_urlsafe(18)
    changed = browser.post(
        "/ui/password",
        data={
            "csrf_token": csrf_of(asked.text),
            "current_password": made.password,
            "new_password": own,
            "repeat_password": own,
        },
    )
    assert "Password changed." in changed.text
    return browser, own


def test_the_live_check_finds_a_message_in_a_list_the_service_renders(
    signed_in: tuple[TestClient, str],
) -> None:
    browser, base = signed_in
    ui_mail = _ui_mail()
    for asked in ({}, {"folder": "inbox", "subject": SUBJECT}):
        page = browser.get(f"{base}/mail", params=asked).text
        # The page hands its list on, which the live check must allow for.
        assert f'href="{base}/mail/{MESSAGE}?list=' in page
        found = ui_mail.message_link(page, base)
        assert found is not None, asked
        assert (found["path"], found["id"]) == (f"{base}/mail/{MESSAGE}", MESSAGE)
        assert browser.get(found["path"]).status_code == 200


def test_the_live_check_works_on_a_mail_it_received(
    signed_in: tuple[TestClient, str], capsys: pytest.CaptureFixture[str]
) -> None:
    """Its steps from the star to the deletion for good, with the words
    the pages answer, every check passed."""
    from common.admin import csrf_of
    from common.run import Run

    browser, base = signed_in
    run = Run()
    csrf = csrf_of(browser.get(f"{base}/compose").text)
    _ui_mail().check_received_mail(run, browser, csrf, f"{base}/mail/{MESSAGE}")
    assert run.failures == 0, capsys.readouterr().out
    assert browser.get(f"{base}/mail/{MESSAGE}").status_code == 404


def test_the_live_check_changes_a_reply_draft(
    signed_in: tuple[TestClient, str], capsys: pytest.CaptureFixture[str]
) -> None:
    """The page of the draft shows the original as well, quote and all."""
    from common.admin import csrf_of
    from common.run import Run

    browser, base = signed_in
    run = Run()
    csrf = csrf_of(browser.get(f"{base}/compose").text)
    _ui_mail().check_reply_draft(run, browser, csrf, base)
    said = capsys.readouterr().out
    assert run.failures == 0 and "no second quote is added" in said, said


def test_the_live_checks_find_a_user_on_the_pages_the_service_renders(
    signed_in: tuple[TestClient, str],
) -> None:
    from common.page import user_link

    browser, _ = signed_in
    # The list of users, and the menu's link to the own page on every page.
    for path in ("/ui/users", "/ui"):
        found = user_link(browser.get(path).text)
        assert found is not None, path
        assert found["path"] == f"/ui/users/{found['id']}"
        assert browser.get(found["path"]).status_code == 200


def test_the_live_check_finds_a_conversation_in_a_list_by_conversations() -> None:
    """The list as the service renders it for an IMAP account, the kind of
    the test accounts: the adapter in memory keeps no conversations."""
    from benethos_mailbox_service.data.models import ThreadSummary
    from benethos_mailbox_service.web.pages.templates import templates

    thread = "thr_" + secrets.token_hex(8)
    base = "/ui/accounts/acc_guard"
    page = templates.env.get_template("partials/thread_list.html").render(
        threads=[
            ThreadSummary(
                id=thread,
                account_id="acc_guard",
                subject=SUBJECT,
                participants=[Address(email="alice@example.org")],
                message_count=2,
                unread_count=0,
            )
        ],
        pages=(None, None),
        account=SimpleNamespace(id="acc_guard"),
        current=SimpleNamespace(id="inbox"),
        tag_names={},
    )
    # The list hands its folder on, which the live check must allow for.
    assert f'href="{base}/threads/{thread}?' in page
    found = _ui_mail().thread_link(page, base)
    assert found is not None
    assert (found["path"], found["id"]) == (f"{base}/threads/{thread}", thread)


def test_the_live_checks_read_the_fields_of_the_forms_the_service_renders(
    signed_in: tuple[TestClient, str],
) -> None:
    from common.admin import csrf_of
    from common.page import field

    browser, base = signed_in
    with TestClient(browser.app) as stranger:
        assert field(stranger.get("/ui/login").text, "nonce")
    compose = browser.get(f"{base}/compose").text
    assert csrf_of(compose)
    assert field(compose, "idempotency_key")
    assert (field(compose, "to"), field(compose, "subject")) == ("", "")
    assert field(compose, "text") == ""
    reply = browser.post(
        f"{base}/compose",
        data={
            "csrf_token": csrf_of(compose),
            "original": MESSAGE,
            "action": "reply",
            "text": "A reply & more",
            "do": "save",
        },
    ).text
    assert field(reply, "to") == "alice@example.org"
    assert field(reply, "subject") == f"Re: {SUBJECT}"
    assert (field(reply, "text") or "").startswith("A reply & more")
    assert field(reply, "no_such_field") is None


def test_the_live_check_reads_the_servers_of_an_account(
    signed_in: tuple[TestClient, str],
) -> None:
    from common.page import field

    from benethos_mailbox_service.data.models import Account

    browser, _ = signed_in
    browser.app.state.services.repositories.accounts.add(  # type: ignore[attr-defined]
        Account(id="acc_imap", provider=ProviderType.IMAP, email="me@example.org"),
        {"host": "imap.example.org", "port": 993, "username": "me@example.org"},
    )
    page = browser.get("/ui/accounts/acc_imap").text
    assert field(page, "host") == "imap.example.org"


def test_the_live_check_of_connected_apps_reads_the_challenge_of_a_consent() -> None:
    from common.page import field

    from benethos_mailbox_service.data.connect import MemoryAuthorizationServer

    server = MemoryAuthorizationServer()
    server.register("An app", ("https://app.example.org/back",), "app-1")
    resource = "https://mcp.example.org/mcp"
    settings = Settings(
        storage="memory",
        sync_interval=0,
        connect_resources=[resource],
        connect_redirect_hosts=["app.example.org"],
        connect_second_factor=False,
    )
    services = build_services(settings, password_hasher=CHEAP, authorization=server)
    browser, _ = _admin_in(settings, services)
    user = services.auth.user_named("admin")
    assert user is not None
    challenge = server.start_consent("app-1", user.id, (resource,))
    page = browser.get("/ui/connect/allow", params={"consent_challenge": challenge})
    assert field(page.text, "consent_challenge") == challenge
    assert field(page.text, "csrf_token")


def test_the_live_checks_read_a_secret_the_service_shows_once(
    signed_in: tuple[TestClient, str],
) -> None:
    """The token of a user and the one-time password of a new one, found
    on the page that shows them and on no page after. Nothing printed."""
    from common.admin import csrf_of, ui_sign_in, ui_token
    from common.page import shown_once

    browser, _ = signed_in
    token = ui_token(browser, "guard")
    assert token.startswith("mbx_")
    users = browser.get("/ui/users").text
    once = browser.post(
        "/ui/users",
        data={
            "csrf_token": csrf_of(users),
            "name": "guard-once",
            "grants": "0",
            "signs_in_to": "ui",
            "one_time": "1",
        },
    )
    password = shown_once(once.text)
    assert password is not None
    assert shown_once(browser.get(str(once.url.path)).text) is None
    with TestClient(browser.app) as other:
        landed = ui_sign_in(other, "guard-once", password)
        assert landed.url.path == "/ui/password"


def test_the_live_check_reads_the_kinds_of_the_audit(
    signed_in: tuple[TestClient, str],
) -> None:
    """The kinds the audit lists after known steps, on its page, by its
    filter and on the own page's recent activity."""
    from common.admin import ui_token
    from common.page import kinds, user_link

    browser, _ = signed_in
    ui_token(browser, "guard")
    listed = kinds(browser.get("/ui/audit").text)
    assert {"auth.signed_in", "users.token_issued"} <= set(listed)
    by_area = kinds(browser.get("/ui/audit", params={"activity": "users"}).text)
    assert by_area and all(kind.startswith("users.") for kind in by_area)
    own = user_link(browser.get("/ui").text)
    assert own is not None
    card = browser.get(f"{own['path']}?tab=activity").text
    assert "Recent activity" in card and "users.token_issued" in kinds(card)


def test_the_live_check_reads_the_hosts_of_connected_apps_on_the_settings_page(
    admin: tuple[TestClient, str, Services], monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.domain.activity import HOST

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    ui = _script(LIVE / "mailbox-service" / "ui.py", "live_ui")
    browser, _, services = admin
    assert "guard.example.org" not in ui._hosts(browser)
    services.settings.live.set("connect_redirect_hosts", ["guard.example.org"], HOST)
    assert ui._hosts(browser) == ["guard.example.org"]


def test_the_live_check_saves_a_host_through_the_form_of_the_page(
    admin: tuple[TestClient, str, Services],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The change of the settings as the live check makes it: refused
    without the password, added and removed with it, every check passed."""
    from common.admin import Admin, csrf_of
    from common.run import Run

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    ui = _script(LIVE / "mailbox-service" / "ui.py", "live_ui")
    browser, password, services = admin
    before = list(services.settings.live.current().connect_redirect_hosts)
    run = Run()
    csrf = csrf_of(browser.get("/ui/settings").text)
    ui.check_settings_change(run, browser, Admin("admin", password, ""), csrf)
    assert run.failures == 0, capsys.readouterr().out
    assert services.settings.live.current().connect_redirect_hosts == before


def test_the_live_check_meets_the_words_of_a_wrong_password_and_code(
    admin: tuple[TestClient, str, Services],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The recovery key and the first device as the live check takes them,
    each with a wrong try first, every check passed."""
    from common.admin import Admin, csrf_of
    from common.run import Run

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    from service_common import ui_factor

    ui = _script(LIVE / "mailbox-service" / "ui.py", "live_ui")
    browser, password, _ = admin
    run = Run()
    csrf = csrf_of(browser.get("/ui/recovery-key").text)
    assert ui.check_recovery_key(run, browser, Admin("admin", password, ""), csrf)
    app, codes = ui_factor._add(run, browser, "Phone", password)
    assert app is not None and len(codes) == 10
    assert run.failures == 0, capsys.readouterr().out


def test_the_live_check_loads_a_template_into_a_user(
    admin: tuple[TestClient, str, Services],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A template made, loaded into a user's form and deleted as the live
    check does it, every check passed, nothing left behind."""
    from common.admin import csrf_of
    from common.run import Run

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    from service_common import ui_users

    browser, _, services = admin
    anna = services.users.create_user(ADMIN_ACCESS, "anna", [], [])
    run = Run()
    csrf = csrf_of(browser.get("/ui/users").text)
    ui_users.check_template(run, browser, csrf, f"/ui/users/{anna.id}")
    assert run.failures == 0, capsys.readouterr().out
    assert services.roles.list_roles(ADMIN_ACCESS) == []
    assert services.users.get_user(ADMIN_ACCESS, anna.id).grants == []


def test_the_live_check_reads_new_recovery_codes(
    admin: tuple[TestClient, str, Services], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first device of a second factor, made as the live check makes
    it, and the recovery codes its page shows. Nothing printed."""

    from common.admin import csrf_of
    from common.page import shown_once

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    from service_common import ui_factor

    from benethos_mailbox_service.data.secrets import totp

    browser, password, _ = admin
    page = browser.get("/ui/second-factor").text
    scan = browser.post(
        "/ui/second-factor/totp/begin",
        data={"csrf_token": csrf_of(page), "name": "Phone", "password": password},
    ).text
    key = shown_once(scan)
    assert key is not None
    app = ui_factor.App(totp.from_base32(key.replace(" ", "")))
    done = browser.post(
        "/ui/second-factor/totp/confirm",
        data={"csrf_token": csrf_of(scan), "code": app.code()},
    ).text
    assert len(re.findall(ui_factor.CODES, done)) == 10


def test_the_live_check_finds_a_token_to_revoke_on_the_access_tab(
    admin: tuple[TestClient, str, Services], monkeypatch: pytest.MonkeyPatch
) -> None:

    from common.admin import csrf_of, ui_token
    from common.page import user_link

    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    from service_common import ui_users

    browser, _, _ = admin
    ui_token(browser, "guard")
    own = user_link(browser.get("/ui/users").text)
    assert own is not None
    access = browser.get(f"{own['path']}?tab=access").text
    token_id = re.search(ui_users.TOKEN_ID, access)
    assert token_id is not None
    revoked = browser.post(
        f"{own['path']}/tokens/{token_id.group(1)}/revoke",
        data={"csrf_token": csrf_of(access)},
    )
    assert revoked.status_code == 200
    assert token_id.group(1) not in browser.get(f"{own['path']}?tab=access").text
