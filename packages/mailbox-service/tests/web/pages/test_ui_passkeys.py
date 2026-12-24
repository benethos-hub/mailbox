"""Passkeys in the UI: made on the page Second factor, signing in after
the password, standing in for a code, and removed
(docs/mailbox-service/AUTHENTICATION.md 4, 5). The browser's part is a passkey in
software."""

from __future__ import annotations

import html
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ActivityFilter, Grant
from benethos_mailbox_service.data.secrets import passkeys
from benethos_mailbox_service.web.pages.templates import PASSKEYS_ELSEWHERE

from ...conftest import ADMIN, UI_PASSWORD, browser_user
from ...passkey_fake import Authenticator
from ...ui_helpers import post, sign_in, try_sign_in

pytestmark = pytest.mark.usefixtures("master_key")

READER = Grant(accounts=["*"], allow=["mail.read"])
ORIGIN = "https://mail.example.org"


@pytest.fixture
def at_https(master_key: None, services: Services) -> TestClient:
    """A browser at the service at a name over HTTPS, where browsers make
    passkeys. Signed in to nothing yet."""
    services.vault.initialize()
    return TestClient(
        create_app(Settings(storage="memory", public_url=ORIGIN), services),
        base_url=ORIGIN,
    )


def options(page: httpx.Response | str, kind: str = "options") -> str:
    """The options the page hands the browser: to sign with a passkey,
    or with ``create`` to make one."""
    text = page if isinstance(page, str) else page.text
    found = re.search(rf'data-passkey-{kind}="([^"]+)"', text)
    assert found is not None, f"no data-passkey-{kind} on the page"
    return html.unescape(found.group(1))


def make(client: TestClient, device: Authenticator, name: str, **proof: str) -> str:
    """A passkey made the way the page makes it: the page it lands on."""
    begun = post(
        client,
        "/ui/second-factor/passkeys/begin",
        {"name": name, "password": UI_PASSWORD, **proof},
    )
    assert begun.status_code == 200, begun.text
    answer = device.create(options(begun, "create"))
    made = post(client, "/ui/second-factor/passkeys/confirm", {"answer": answer})
    assert made.status_code == 200
    return made.text


def signed_up(at_https: TestClient, services: Services) -> tuple[str, Authenticator]:
    """A reader signed in, with the passkey Laptop: its name."""
    name, password = browser_user(services, READER)
    sign_in(at_https, name, password)
    laptop = Authenticator(origin=ORIGIN)
    page = make(at_https, laptop, "Laptop")
    assert "Second factor on." in page
    assert len(re.findall(r"<li>[0-9A-Z]{5}-[0-9A-Z]{5}-[0-9A-Z]{5}</li>", page)) == 10
    return name, laptop


def code_page(client: TestClient, page: str, **data: str) -> str:
    """The code page shown as ``page``, sent as a browser sends it:
    where it leads."""
    nonce = re.search(r'name="nonce" value="([^"]+)"', page)
    assert nonce is not None
    answer = client.post(
        "/ui/login/code",
        data={"nonce": nonce.group(1), "code": "", **data},
        follow_redirects=False,
    )
    assert answer.status_code == 303
    return str(answer.headers["location"])


def credentials(services: Services) -> list[str]:
    found = services.audit.list_activity(
        ADMIN, limit=50, matching=ActivityFilter(activity="auth.signed_in")
    )
    return [record.credential or "" for record in found.items]


def test_a_passkey_is_made_on_the_page(
    at_https: TestClient, services: Services
) -> None:
    name, _ = signed_up(at_https, services)
    page = at_https.get("/ui/second-factor").text
    assert '<td class="name">Laptop</td>' in page
    assert '<script src="/ui/static/js/passkey.js" defer></script>' in page
    user = services.auth.user_named(name)
    assert user is not None
    assert [p.name for p in services.factors.of(ADMIN, user.id).passkeys] == ["Laptop"]
    # The session that made it carries on.
    assert at_https.get("/ui").status_code == 200


def test_a_passkey_signs_in_after_the_password(
    at_https: TestClient, services: Services
) -> None:
    name, laptop = signed_up(at_https, services)
    browser = TestClient(at_https.app, base_url=ORIGIN)
    landed = try_sign_in(browser, name, UI_PASSWORD, next="/ui/mail")
    assert landed.headers["location"] == "/ui/login/code"
    page = browser.get("/ui/login/code").text
    # The passkey first, the others listed after "Try another way".
    assert 'data-way="passkey"' in page and 'data-way-pick="passkey"' in page
    assert 'data-way-pick="recovery"' in page and "Recovery code" in page
    assert 'data-way="totp"' not in page
    # The passkey is a block of its own, as strong as a field.
    assert 'class="factor-pass"' in page
    assert "Your browser asks for your PIN, fingerprint, face or security key." in page
    answer = laptop.get(options(page))
    assert code_page(browser, page, passkey=answer) == "/ui/mail"
    assert browser.get("/ui").status_code == 200
    assert credentials(services)[0] == "password+passkey"


def test_a_passkey_answer_counts_once(at_https: TestClient, services: Services) -> None:
    name, laptop = signed_up(at_https, services)
    browser = TestClient(at_https.app, base_url=ORIGIN)
    try_sign_in(browser, name, UI_PASSWORD)
    answer = laptop.get(options(browser.get("/ui/login/code")))
    # The page shown again offers a new challenge: the old answer is void.
    again = browser.get("/ui/login/code").text
    assert code_page(browser, again, passkey=answer) == "/ui/login/code?wrong=1"
    page = browser.get("/ui/login/code?wrong=1").text
    said = "Wrong code or passkey. Try the passkey again, or a recovery code."
    assert said in page
    assert code_page(browser, page, passkey=laptop.get(options(page))) == "/ui"
    assert "You signed in with a recovery code" not in browser.get("/ui").text


def test_a_passkey_of_another_origin_does_not_sign_in(
    at_https: TestClient, services: Services
) -> None:
    name, laptop = signed_up(at_https, services)
    browser = TestClient(at_https.app, base_url=ORIGIN)
    try_sign_in(browser, name, UI_PASSWORD)
    laptop.origin = "https://evil.example"
    page = browser.get("/ui/login/code").text
    answer = laptop.get(options(page))
    assert code_page(browser, page, passkey=answer) == "/ui/login/code?wrong=1"


def test_a_passkey_stands_in_for_a_code(
    at_https: TestClient, services: Services
) -> None:
    _, laptop = signed_up(at_https, services)
    page = at_https.get("/ui/second-factor")
    renewed = post(
        at_https,
        "/ui/second-factor/codes",
        {"password": UI_PASSWORD, "passkey": laptop.get(options(page))},
    )
    assert "New recovery codes." in renewed.text
    # A second passkey, confirmed with the first.
    page = at_https.get("/ui/second-factor")
    made = make(
        at_https,
        Authenticator(origin=ORIGIN),
        "Key",
        passkey=laptop.get(options(page)),
    )
    assert "Passkey Key added." in made
    assert '<td class="name">Key</td>' in made


def test_a_passkey_is_renamed_and_removed(
    at_https: TestClient, services: Services
) -> None:
    name, laptop = signed_up(at_https, services)
    user = services.auth.user_named(name)
    assert user is not None
    [passkey] = services.factors.of(ADMIN, user.id).passkeys
    renamed = post(
        at_https,
        "/ui/second-factor/passkeys/rename",
        {"device": passkey.id, "name": "Work laptop"},
    )
    assert "Passkey renamed." in renamed.text
    page = at_https.get("/ui/second-factor")
    removed = post(
        at_https,
        "/ui/second-factor/passkeys/remove",
        {
            "device": passkey.id,
            "password": UI_PASSWORD,
            "passkey": laptop.get(options(page)),
        },
    )
    assert "Passkey removed. The second factor is off." in removed.text
    assert not services.auth.has_second_factor(user.id)


def test_one_removal_takes_one_passkey(
    at_https: TestClient, services: Services
) -> None:
    """Each row has a dialog of its own, as a device of the app's codes."""
    name, laptop = signed_up(at_https, services)
    page = at_https.get("/ui/second-factor")
    key = Authenticator(origin=ORIGIN)
    make(at_https, key, "Key", passkey=laptop.get(options(page)))
    user = services.auth.user_named(name)
    assert user is not None
    held = [p.id for p in services.factors.of(ADMIN, user.id).passkeys]
    page = at_https.get("/ui/second-factor")
    proof = {"password": UI_PASSWORD, "passkey": laptop.get(options(page))}
    removed = post(
        at_https, "/ui/second-factor/passkeys/remove", {"device": held, **proof}
    )
    assert "Passkey removed." in removed.text
    assert "The second factor is off." not in removed.text
    assert len(services.factors.of(ADMIN, user.id).passkeys) == 1


def test_an_administrator_removes_a_passkey(
    ui: TestClient, at_https: TestClient, services: Services
) -> None:
    anna = at_https
    name, _ = signed_up(anna, services)
    user = services.auth.user_named(name)
    assert user is not None
    page = ui.get(f"/ui/users/{user.id}?tab=access").text
    assert "<td>Passkey</td>" in page
    [passkey] = services.factors.of(ADMIN, user.id).passkeys
    removed = post(
        ui, f"/ui/users/{user.id}/second-factor/passkeys/{passkey.id}/remove"
    )
    assert "Passkey removed." in removed.text
    assert not services.auth.has_second_factor(user.id)
    assert anna.get("/ui", follow_redirects=False).status_code == 303


def test_a_setup_without_an_answer_stores_nothing(
    at_https: TestClient, services: Services
) -> None:
    name, password = browser_user(services, READER)
    sign_in(at_https, name, password)
    post(
        at_https,
        "/ui/second-factor/passkeys/begin",
        {"name": "Laptop", "password": UI_PASSWORD},
    )
    page = post(at_https, "/ui/second-factor/passkeys/confirm", {"answer": ""})
    assert "No passkey was made." in page.text
    elsewhere = Authenticator(origin="https://evil.example")
    begun = post(
        at_https,
        "/ui/second-factor/passkeys/begin",
        {"name": "Laptop", "password": UI_PASSWORD},
    )
    answer = elsewhere.create(options(begun, "create"))
    refused = post(at_https, "/ui/second-factor/passkeys/confirm", {"answer": answer})
    assert "not created" in refused.text
    user = services.auth.user_named(name)
    assert user is not None
    assert not services.auth.has_second_factor(user.id)


def test_a_cancelled_setup_is_gone(at_https: TestClient, services: Services) -> None:
    name, password = browser_user(services, READER)
    sign_in(at_https, name, password)
    post(
        at_https,
        "/ui/second-factor/passkeys/begin",
        {"name": "Laptop", "password": UI_PASSWORD},
    )
    making = at_https.get("/ui/second-factor").text
    assert '<button type="submit" form="passkey-cancel">Cancel</button>' in making
    page = post(at_https, "/ui/second-factor/passkeys/cancel")
    assert "data-passkey-create" not in page.text
    late = post(at_https, "/ui/second-factor/passkeys/confirm", {"answer": "{}"})
    assert "The setup ran out." in late.text


def test_without_https_the_page_offers_no_passkey(services: Services) -> None:
    """At an address over HTTP a browser makes none: the page says so."""
    services.vault.initialize()
    plain = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, READER)
    sign_in(plain, name, password)
    page = plain.get("/ui/second-factor").text
    # A plain remark, not the green of a success, in the one wording.
    assert f'<div class="notice">{PASSKEYS_ELSEWHERE}</div>' in page
    assert "add-passkey" not in page
    refused = post(
        plain,
        "/ui/second-factor/passkeys/begin",
        {"name": "Laptop", "password": UI_PASSWORD},
    )
    assert PASSKEYS_ELSEWHERE in refused.text


def test_a_passkey_without_a_kept_challenge_is_a_wrong_try(
    at_https: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The challenge went with the first try. A passkey sent after it is
    no answer to anything: a wrong try, never checked."""
    name, laptop = signed_up(at_https, services)
    browser = TestClient(at_https.app, base_url=ORIGIN)
    try_sign_in(browser, name, UI_PASSWORD)
    page = browser.get("/ui/login/code").text
    answer = laptop.get(options(page))
    assert code_page(browser, page, code="000000").startswith("/ui/login/code?wrong")
    checked: list[object] = []
    real = passkeys.asserted
    monkeypatch.setattr(
        passkeys, "asserted", lambda *args: checked.append(args) or real(*args)
    )
    assert code_page(browser, page, passkey=answer) == "/ui/login/code?wrong=1"
    assert checked == []


def _dialog(page: str, dialog: str) -> str:
    found = re.search(rf'<dialog[^>]*id="{dialog}".*?</dialog>', page, re.S)
    assert found, f"no dialog {dialog}"
    return found[0]


@pytest.mark.parametrize(
    ("path", "dialog", "password_id"),
    [
        ("/ui/second-factor/totp/begin", "add-device", "f-add-password"),
        ("/ui/second-factor/passkeys/begin", "add-passkey", "f-passkey-password"),
    ],
)
def test_a_refused_dialog_keeps_the_name_and_never_the_password(
    at_https: TestClient,
    services: Services,
    path: str,
    dialog: str,
    password_id: str,
) -> None:
    """The dialog opens again with the name typed and the cursor in the
    password, which is never shown again (UI 4.7)."""
    name, password = browser_user(services, READER)
    sign_in(at_https, name, password)
    wrong = "not-the-one-typed"
    refused = post(at_https, path, {"name": "Tablet", "password": wrong})
    shown = _dialog(refused.text, dialog)
    assert "data-open" in shown
    assert 'value="Tablet"' in shown
    assert re.search(rf'id="{password_id}"[^>]*autofocus', shown)
    assert wrong not in refused.text
    # Only the next page shows it.
    assert 'value="Tablet"' not in at_https.get("/ui/second-factor").text


def test_the_own_page_offers_one_challenge_to_both_its_forms(
    at_https: TestClient, services: Services
) -> None:
    """The tab Settings of the own page asks a second step for the
    password and for the addresses. The session keeps one challenge, so
    both carry it, and a passkey saves the addresses."""
    name, password = browser_user(services, READER, service=["attach.own"])
    sign_in(at_https, name, password)
    laptop = Authenticator(origin=ORIGIN)
    make(at_https, laptop, "Laptop")
    urls = {"attach_urls": ["https://files.example.org/shared/"]}
    reviewed = post(at_https, "/ui/attach-urls", {**urls, "step": "review"}).text
    assert len(set(re.findall(r'data-passkey-options="([^"]+)"', reviewed))) == 1
    assert 'data-way="passkey"' in _dialog(reviewed, "save-urls")
    answer = laptop.get(options(_dialog(reviewed, "save-urls")))
    saved = post(
        at_https,
        "/ui/attach-urls",
        {**urls, "password": UI_PASSWORD, "passkey": answer},
    )
    assert "Saved. 1 kept." in saved.text
