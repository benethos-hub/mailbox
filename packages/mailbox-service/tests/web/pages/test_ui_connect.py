"""An app signs in and the person is asked, in the UI (CONCEPT 7.9):
each way through the two routes, the authorization server in memory."""

from __future__ import annotations

import html
import logging
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.connect.memory import SERVER
from benethos_mailbox_service.domain.connect import OTHER_HOST
from benethos_mailbox_service.domain.connect.service import NOT_ALLOWED

from ...conftest import CHEAP, browser_admin
from ...ui_helpers import csrf_of, sign_in, try_sign_in
from .factor_page_helpers import code_after, code_form, with_factor

MCP = "https://mcp.example.org/mcp"
BACK = "https://claude.ai/api/mcp/auth_callback"


class Connecting:
    def __init__(self, **settings: Any) -> None:
        self.server = MemoryAuthorizationServer()
        self.server.register("Claude <b>", (BACK,), "app-1")
        chosen = Settings(
            storage="memory",
            sync_interval=0,
            connect_resources=[MCP],
            **{"connect_second_factor": False, **settings},
        )
        self.services: Services = build_services(
            chosen, password_hasher=CHEAP, authorization=self.server
        )
        self.name, self.password = browser_admin(self.services)
        self.user_id = self.services.auth.user_named(self.name).id  # type: ignore[union-attr]
        self.client = TestClient(create_app(chosen, self.services))

    def signed_in(self) -> Connecting:
        sign_in(self.client, self.name, self.password)
        return self

    def login(self, challenge: str) -> Any:
        return self.client.get(
            "/ui/connect/sign-in",
            params={"login_challenge": challenge},
            follow_redirects=False,
        )


def target_of(page: str) -> str:
    found = re.search(r'content="0;url=([^"]+)"', page)
    assert found is not None, page
    return html.unescape(found.group(1))


@pytest.fixture
def connecting() -> Connecting:
    return Connecting().signed_in()


def test_without_a_server_there_is_no_route(client: TestClient) -> None:
    assert client.get("/ui/connect/login?login_challenge=x").status_code == 404


@pytest.mark.parametrize(
    ("entry", "field", "on"),
    [
        ("login", "login_challenge", "sign-in"),
        ("consent", "consent_challenge", "allow"),
    ],
)
def test_the_way_in_goes_on_from_this_site(entry: str, field: str, on: str) -> None:
    """A browser coming from the authorization server sends no cookie of
    SameSite=Strict: the page of this site sends it on, reading no
    session."""
    connecting = Connecting()
    answer = connecting.client.get(f"/ui/connect/{entry}", params={field: "c-1"})
    assert answer.status_code == 200
    assert target_of(answer.text) == f"/ui/connect/{on}?{field}=c-1"
    assert connecting.server.asked == 0


def test_without_a_session_the_sign_in_comes_first() -> None:
    connecting = Connecting()
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    answer = connecting.login(challenge)
    assert answer.status_code == 303
    assert answer.headers["location"].startswith("/ui/login?next=/ui/connect/sign-in")
    assert connecting.server.refused == []


@pytest.mark.usefixtures("master_key")
def test_the_challenge_comes_back_through_the_password_and_the_code() -> None:
    """The sign-in of an app without a session: the password, the code
    of a second factor, and back to the app's sign-in with its own
    challenge."""
    connecting = Connecting()
    connecting.services.vault.initialize()
    secret, _ = with_factor(connecting.services, connecting.name)
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    first = connecting.login(challenge)
    assert first.status_code == 303
    (next_page,) = parse_qs(urlsplit(first.headers["location"]).query)["next"]
    signed = try_sign_in(
        connecting.client, connecting.name, connecting.password, next_page
    )
    assert signed.status_code == 303
    assert signed.headers["location"].startswith("/ui/login/code")
    back = code_form(connecting.client, code_after(secret))
    assert urlsplit(back).path == "/ui/connect/sign-in"
    assert parse_qs(urlsplit(back).query) == {"login_challenge": [challenge]}


def test_the_whole_way_allowed(connecting: Connecting) -> None:
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    leave = connecting.login(challenge)
    assert leave.status_code == 200
    consent = target_of(leave.text)
    assert consent.startswith(f"{SERVER}/consent?consent_challenge=")
    here = consent.removeprefix(SERVER).replace("/consent", "/ui/connect/consent")
    page = connecting.client.get(target_of(connecting.client.get(here).text))
    assert page.status_code == 200
    assert "Claude &lt;b&gt;" in page.text and "Claude <b>" not in page.text
    assert '<span class="mono">claude.ai</span>' in page.text
    assert connecting.name in page.text
    answer = connecting.client.post(
        "/ui/connect/allow",
        data={
            "csrf_token": csrf_of(page.text),
            "consent_challenge": consent.split("=", 1)[1],
            "decision": "allow",
        },
    )
    assert target_of(answer.text) == f"{BACK}?code=issued"
    assert connecting.server.accepted == [(connecting.user_id, "app-1", (MCP,))]


def consent_page(connecting: Connecting, app_id: str = "app-1") -> tuple[str, str]:
    challenge = connecting.server.start_consent(app_id, connecting.user_id, (MCP,))
    page = connecting.client.get(
        "/ui/connect/allow", params={"consent_challenge": challenge}
    )
    assert page.status_code == 200
    return challenge, csrf_of(page.text)


def test_denied_the_app_learns_so(connecting: Connecting) -> None:
    challenge, csrf = consent_page(connecting)
    answer = connecting.client.post(
        "/ui/connect/allow",
        data={"csrf_token": csrf, "consent_challenge": challenge, "decision": "deny"},
    )
    assert target_of(answer.text) == f"{BACK}?error=access_denied"
    assert connecting.server.refused == [NOT_ALLOWED]
    assert connecting.server.accepted == []
    # The page says what happened, not that it connects.
    assert "<h1>Denied</h1>" in answer.text
    assert "Denied. Nothing was shared with the app." in answer.text
    assert ">Back to the app</a>" in answer.text and "Connecting" not in answer.text


def test_a_consent_without_the_forgery_token_is_refused(
    connecting: Connecting,
) -> None:
    challenge, _ = consent_page(connecting)
    answer = connecting.client.post(
        "/ui/connect/allow",
        data={"consent_challenge": challenge, "decision": "allow"},
    )
    assert answer.status_code == 403
    assert connecting.server.accepted == []


def test_an_app_allowed_before_is_not_asked_again(connecting: Connecting) -> None:
    challenge, csrf = consent_page(connecting)
    connecting.client.post(
        "/ui/connect/allow",
        data={"csrf_token": csrf, "consent_challenge": challenge, "decision": "allow"},
    )
    again = connecting.server.start_consent("app-1", connecting.user_id, (MCP,))
    answer = connecting.client.get(
        "/ui/connect/allow", params={"consent_challenge": again}
    )
    assert target_of(answer.text) == f"{BACK}?code=issued"


def test_an_app_that_goes_back_elsewhere_is_refused_here(
    connecting: Connecting,
) -> None:
    connecting.server.register("Other", (BACK, "https://example.org/back"), "app-2")
    challenge = connecting.server.start_sign_in("app-2", (MCP,))
    answer = connecting.login(challenge)
    assert answer.status_code == 403
    assert "This app cannot connect" in answer.text
    assert "example.org/back" not in answer.text
    assert 'http-equiv="refresh"' not in answer.text
    assert connecting.server.refused == [OTHER_HOST]


def test_a_user_without_a_second_factor_is_told_what_is_missing() -> None:
    connecting = Connecting(connect_second_factor=True).signed_in()
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    answer = connecting.login(challenge)
    assert answer.status_code == 403
    assert "You have no second factor yet." in answer.text
    assert "the user" not in answer.text
    assert 'href="/ui/second-factor"' in answer.text
    assert connecting.server.refused == []


def test_a_disabled_user_does_not_reach_the_sign_in_of_an_app(
    connecting: Connecting,
) -> None:
    """Its session ends with the user, so the sign-in sends it to the UI's
    own: the rule of connected apps is not asked."""
    users = connecting.services.repositories.users
    users.save(users.get(connecting.user_id).model_copy(update={"disabled": True}))
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    answer = connecting.login(challenge)
    assert answer.status_code == 303
    assert answer.headers["location"].startswith("/ui/login")
    assert connecting.server.accepted == []


def test_a_consent_of_another_user_is_refused(connecting: Connecting) -> None:
    challenge = connecting.server.start_consent("app-1", "usr_other", (MCP,))
    answer = connecting.client.get(
        "/ui/connect/allow", params={"consent_challenge": challenge}
    )
    assert answer.status_code == 403
    assert connecting.server.accepted == []


def test_an_address_not_served_is_refused(connecting: Connecting) -> None:
    challenge = connecting.server.start_consent(
        "app-1", connecting.user_id, ("https://other.example.org/mcp",)
    )
    answer = connecting.client.get(
        "/ui/connect/allow", params={"consent_challenge": challenge}
    )
    assert answer.status_code == 403
    assert connecting.server.refused and connecting.server.accepted == []


@pytest.mark.parametrize("challenge", ["", "unknown"])
def test_an_unknown_or_used_challenge_is_our_own_error(
    connecting: Connecting, challenge: str
) -> None:
    answer = connecting.login(challenge)
    assert answer.status_code == 404
    assert "unknown or was used" in answer.text


def test_a_used_challenge_is_not_taken_twice(connecting: Connecting) -> None:
    challenge = connecting.server.start_sign_in("app-1", (MCP,))
    assert connecting.login(challenge).status_code == 200
    assert connecting.login(challenge).status_code == 404


def test_the_server_away_answers_503(connecting: Connecting) -> None:
    connecting.server.away = True
    answer = connecting.login("any")
    assert answer.status_code == 503
    assert answer.headers["retry-after"] == "30"


def test_each_outcome_is_logged_and_audited_without_a_challenge(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    connecting = Connecting(connect_second_factor=True).signed_in()
    connecting.server.register("Other", ("https://example.org/back",), "app-2")
    challenges = [
        connecting.server.start_sign_in("app-2", (MCP,)),
        connecting.server.start_sign_in("app-1", (MCP,)),
    ]
    for challenge in challenges:
        connecting.login(challenge)
    connecting.services.auth.connected.refusal = lambda user: None  # type: ignore[method-assign]
    allowed, csrf = consent_page(connecting)
    connecting.client.post(
        "/ui/connect/allow",
        data={"csrf_token": csrf, "consent_challenge": allowed, "decision": "allow"},
    )
    connecting.server.register("Third", (BACK,), "app-3")
    denied, csrf = consent_page(connecting, "app-3")
    connecting.client.post(
        "/ui/connect/allow",
        data={"csrf_token": csrf, "consent_challenge": denied, "decision": "deny"},
    )
    who = f"{connecting.name} ({connecting.user_id})"
    lines = [r.getMessage() for r in caplog.records if " app " in r.getMessage()]
    assert lines == [
        f"{who} started app Other (app-2), refused from testclient: "
        "it goes back to a host this service does not allow",
        f"{who} may not connect app Claude <b> (app-1) from testclient: "
        "the user has no second factor",
        f"{who} connected app Claude <b> (app-1), back to claude.ai from testclient",
        f"{who} did not allow app Third (app-3) from testclient",
    ]
    # The service's own lines: the access log drops the query anyway.
    service = "\n".join(
        r.getMessage()
        for r in caplog.records
        if r.name.startswith("benethos_mailbox_service")
    )
    for challenge in (*challenges, allowed, denied):
        assert challenge not in service
    kept = connecting.services.audit.list_activity(
        connecting.services.auth.access_of(connecting.user_id),  # type: ignore[arg-type]
        limit=20,
        matching=None,
    )
    assert {r.activity for r in kept.items} >= {
        "connect.app_refused",
        "connect.user_refused",
        "connect.made",
        "connect.denied",
    }


def test_the_consent_offers_a_way_to_be_someone_else(
    connecting: Connecting,
) -> None:
    challenge = connecting.server.start_consent("app-1", connecting.user_id, (MCP,))
    page = connecting.client.get(
        "/ui/connect/allow", params={"consent_challenge": challenge}
    ).text
    other = page.split('action="/ui/logout"', 1)[1].split("</form>", 1)[0]
    assert "Not you?" in other and ">Sign out</button>" in other
    assert "start connecting in the app again" in other
