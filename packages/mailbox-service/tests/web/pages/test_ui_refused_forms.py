"""What a refused form leaves for its page (docs/mailbox-service/ui/pages.md
4.7): each refusal is shown once, also where its dialog is gone, stands
at its field, and what was typed is still there."""

from __future__ import annotations

import re
from collections import Counter
from html import unescape
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import WebhookCreate

from ...conftest import ADMIN, UI_PASSWORD, browser_admin
from ...ui_helpers import post, try_sign_in
from .factor_page_helpers import code_form, with_factor

pytestmark = pytest.mark.usefixtures("master_key")

WRONG = {"password": "not the one"}
NEVER_SHOWN = "typed-and-never-sent-back"


def _notices(page: str) -> list[str]:
    """What the page says is wrong, at its top and in an open dialog."""
    found = re.findall(r'<div class="notice err" role="alert">(.*?)</div>', page)
    return [unescape(said) for said in found]


def _marked(page: str) -> list[str]:
    return re.findall(r'aria-invalid="true" aria-describedby="e-([\w.-]+)[ "]', page)


def _at(page: str, where: str) -> str:
    [said] = re.findall(rf'<span class="field-error" id="e-{where}"[^>]*>(.*?)<', page)
    return unescape(said)


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/ui/second-factor/totp/remove", {"device": "totp_gone", **WRONG}),
        ("/ui/second-factor/passkeys/remove", {"device": "pk_gone", **WRONG}),
        ("/ui/second-factor/codes", WRONG),
        ("/ui/settings/import", WRONG),
        ("/ui/settings/app/google/remove", WRONG),
        ("/ui/settings/app/google/take", WRONG),
        ("/ui/settings/app/nobody", WRONG),
        ("/ui/settings/connect_loopback/take", WRONG),
    ],
)
def test_a_refusal_whose_dialog_is_gone_stands_at_the_top(
    ui: TestClient, path: str, fields: dict[str, str]
) -> None:
    """What another tab or another person did meanwhile took the dialog
    from the page: the form did not go through, and the page says so."""
    page = post(ui, path, fields).text
    assert not re.search(r"<dialog [^>]* data-open", page)
    [said] = _notices(page)
    assert said


def test_a_taken_name_is_marked_whatever_it_says(
    ui: TestClient, services: Services
) -> None:
    """The name typed holds the word of another field."""
    services.users.create_user(ADMIN, "description-bot", [], [])
    anna = services.users.create_user(ADMIN, "anna", [], [])
    for path in ("/ui/users", f"/ui/users/{anna.id}/about"):
        page = post(ui, path, {"name": "description-bot", "description": ""}).text
        assert _marked(page) == ["name"], path
        assert _at(page, "name") == "A user named description-bot exists."


def test_the_api_answers_a_refusal_as_before(client: TestClient) -> None:
    client.post("/v1/users", json={"name": "anna"})
    refused = client.post("/v1/users", json={"name": "anna"})
    assert refused.status_code == 409
    assert refused.json()["error"].keys() == {"code", "message"}


@pytest.mark.parametrize(
    ("fields", "field", "says"),
    [
        ({"url": "https://a.example", "every": "1"}, "events", "at least one event"),
        (
            {"url": "https://a.example", "events": "message.created"},
            "accounts",
            "Choose the accounts",
        ),
        (
            {"url": "ftp://a.example", "events": "message.created", "every": "1"},
            "url",
            "starts with https://",
        ),
    ],
)
def test_a_webhook_marks_its_field(
    ui: TestClient, services: Services, fields: dict[str, str], field: str, says: str
) -> None:
    services.vault.initialize()
    page = post(ui, "/ui/webhooks", fields).text
    assert _marked(page) == [field]
    assert says in _at(page, field)
    admin = services.auth.user_named("admin")
    assert admin is not None
    access = services.auth.access_of(admin.id)
    assert access is not None
    made = services.webhooks.create_webhook(
        access, WebhookCreate(url="https://b.example", events=["message.created"])
    )
    page = post(ui, f"/ui/webhooks/{made.id}", fields).text
    assert _marked(page) == [field]


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"name": "x\x07", "days": ""}, "token-name"),
        ({"name": "x", "days": "soon"}, "token-days"),
        ({"name": "x", "days": "0"}, "token-days"),
        ({"name": "x", "days": "99999"}, "token-days"),
    ],
)
def test_a_token_marks_its_field(
    ui: TestClient, services: Services, fields: dict[str, str], field: str
) -> None:
    anna = services.users.create_user(ADMIN, "anna", [], [])
    page = post(ui, f"/ui/users/{anna.id}/tokens", fields).text
    assert _marked(page) == [field]


def test_a_role_marks_its_name(ui: TestClient) -> None:
    for name, says in (("", "needs a name"), ("reader", "exists")):
        post(ui, "/ui/roles", {"id": "reader"})
        page = post(ui, "/ui/roles", {"id": name}).text
        assert _marked(page) == ["id"]
        assert says in _at(page, "id")


def test_the_password_of_another_user_marks_its_field(
    ui: TestClient, services: Services
) -> None:
    anna = services.users.create_user(ADMIN, "anna", [], [], ui_sign_in=True)
    path = f"/ui/users/{anna.id}/password"
    page = post(ui, path, {"new_password": "short", "repeat_password": "short"}).text
    assert _marked(page) == ["new"]
    assert "at least 15 characters" in _at(page, "new")
    page = post(ui, path, {"new_password": UI_PASSWORD, "repeat_password": "no"}).text
    assert _marked(page) == ["repeat"]
    assert 'data-same-as="f-new"' in page


def test_what_was_typed_for_an_app_is_still_there(
    ui: TestClient, services: Services
) -> None:
    services.vault.initialize()
    typed = {"client_id": "typed-id", "tenant": "consumers", "secret": NEVER_SHOWN}
    page = post(ui, "/ui/settings/app/microsoft", {**typed, **WRONG}).text
    dialog = page.split('id="app-microsoft"', 1)[1].split("</dialog>", 1)[0]
    assert 'value="typed-id"' in dialog and 'value="consumers"' in dialog
    assert NEVER_SHOWN not in page
    google = page.split('id="app-google"', 1)[1].split("</dialog>", 1)[0]
    assert "typed-id" not in google
    assert "typed-id" not in ui.get("/ui/settings").text


def test_an_address_that_cannot_be_looked_up_is_still_there(ui: TestClient) -> None:
    answer = post(ui, "/ui/accounts/discover", {"email": "name@localhost"})
    assert len(_notices(answer.text)) == 1
    assert 'value="name@localhost"' in answer.text


def test_a_list_of_the_settings_marks_its_refused_entry(ui: TestClient) -> None:
    data = {
        "held": "attach_urls",
        "step": "review",
        "was.attach_urls": "[]",
        "s.attach_urls": "ftp://x",
    }
    answer = post(ui, "/ui/settings", data)
    assert answer.status_code == 400
    assert _marked(answer.text) == ["s.attach_urls"]
    said = _at(answer.text, "s.attach_urls")
    assert said.lower() == "an address is http or https and names a host."
    assert "Value error" not in answer.text
    assert "MAILBOX_SERVICE_ATTACH_URLS" not in _notices(answer.text)[0]


def test_an_address_of_the_own_list_is_marked(
    ui: TestClient, services: Services
) -> None:
    form = {"step": "review", "attach_urls": "ftp://x"}
    page = post(ui, "/ui/attach-urls", form).text
    assert _marked(page) == ["attach_urls"]
    assert (
        _at(page, "attach_urls").lower()
        == "an address is http or https and names a host."
    )


class _Doubles(HTMLParser):
    """The attributes a tag of the page carries twice."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        counted = Counter(name for name, _ in attrs)
        self.found += [f"{tag} {name}" for name, n in counted.items() if n > 1]


def test_no_tag_of_a_refused_page_carries_an_attribute_twice(
    ui: TestClient, services: Services
) -> None:
    """A browser keeps the first of two, so a screen reader would hear the
    hint and not the refusal."""
    services.vault.initialize()
    anna = services.users.create_user(ADMIN, "anna", [], [], ui_sign_in=True)
    long = "x" * 201
    refused = [
        ("/ui/users", {"name": "bob", "description": long}),
        ("/ui/users", {"name": "anna"}),
        (f"/ui/users/{anna.id}/about", {"name": "anna", "description": long}),
        ("/ui/time-zone", {"zone": "Europe/Berlni"}),
        (
            "/ui/password",
            {
                "current_password": UI_PASSWORD,
                "new_password": "short",
                "repeat_password": "short",
            },
        ),
        ("/ui/password", {"new_password": "one", "repeat_password": "two"}),
        ("/ui/roles", {"id": ""}),
        ("/ui/webhooks", {"url": "ftp://x", "events": "message.created", "every": "1"}),
        (
            "/ui/settings",
            {"held": "audit_days", "step": "review", "s.audit_days": "x"},
        ),
    ]
    for path, fields in refused:
        page = post(ui, path, fields).text
        assert len(_marked(page)) == 1, path
        doubles = _Doubles()
        doubles.feed(page)
        assert doubles.found == [], path


ASKED = "/ui/connect/sign-in?login_challenge=abc"


def test_the_page_asked_for_is_kept_through_a_wrong_password(
    app_client: TestClient, services: Services
) -> None:
    name, password = browser_admin(services)
    refused = try_sign_in(app_client, name, "not the one", ASKED)
    page = app_client.get(refused.headers["location"]).text
    assert "Wrong user name or password." in page
    kept = re.search(r'name="next" value="([^"]+)"', page)
    assert kept is not None and unescape(kept[1]) == ASKED
    # Another site is no page of this service.
    away = try_sign_in(app_client, name, "not the one", "https://other.example/")
    assert away.headers["location"] == "/ui/login?notice=invalid"
    done = try_sign_in(app_client, name, password, unescape(kept[1]))
    assert done.headers["location"] == ASKED


def test_the_page_asked_for_is_kept_through_the_last_wrong_code(
    app_client: TestClient, services: Services
) -> None:
    services.vault.initialize()
    name, password = browser_admin(services)
    with_factor(services, name)
    try_sign_in(app_client, name, password, ASKED)
    page = app_client.get("/ui/login/code").text
    cancel = re.search(r'href="([^"]+)">Cancel', page)
    assert cancel is not None
    assert unescape(cancel[1]).startswith("/ui/login?next=")
    where = ""
    for _ in range(10):
        where = code_form(app_client, "XXXXX-XXXXX-XXXXX")
        if not where.startswith("/ui/login/code"):
            break
    assert "notice=" in where and "next=%2Fui%2Fconnect" in where


def test_a_link_writes_no_provider_into_the_page(ui: TestClient) -> None:
    said = "the service was moved, sign in elsewhere"
    page = ui.get(f"/ui/oauth/{said}/finish").text
    assert said not in page
    assert _notices(page) == ["Unknown provider."]
    for unknown in (said, "..%5Cusers%3Fq=x"):
        assert ui.get(f"/ui/oauth/{unknown}/callback").status_code == 404
