"""The limits of the web layer: the size of a request body, refused with
413 before it is read whole, and the requests a minute, refused with 429."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.rights import permissions
from benethos_mailbox_service.domain.settings import LiveSettings
from benethos_mailbox_service.web import limits
from benethos_mailbox_service.web.api import PREFIX as API_PREFIX
from benethos_mailbox_service.web.limits import Buckets, RequestLimits

from ..clocks import Seconds
from ..conftest import ADMIN, METHODS, bearer_for, browser_admin
from ..ui_helpers import csrf_of, sign_in

LIMIT = 4096


@pytest.fixture(autouse=True)
def small_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    # Read when the app builds its middleware, at the first request.
    monkeypatch.setattr(limits, "MAX_BODY", LIMIT)


def test_a_declared_body_above_the_limit_is_refused(
    client: TestClient, account_id: str, services: Services
) -> None:
    answer = client.post(
        f"/v1/accounts/{account_id}/send",
        json={"to": [{"email": "you@example.com"}], "text": "x" * LIMIT},
    )
    assert answer.status_code == 413
    assert answer.json()["error"]["code"] == "payload_too_large"
    assert services.adapters.get(account_id).outbox == []  # type: ignore[attr-defined]


def test_a_chunked_body_is_cut_off_at_the_limit(
    client: TestClient, account_id: str
) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"to": [{"email": "you@example.com"}], "text": "'
        for _ in range(8):
            yield b"x" * 1024
        yield b'"}'

    answer = client.post(
        f"/v1/accounts/{account_id}/send",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert answer.status_code == 413
    assert answer.json()["error"]["code"] == "payload_too_large"


def test_a_body_within_the_limit_passes(client: TestClient, account_id: str) -> None:
    answer = client.post(
        f"/v1/accounts/{account_id}/send",
        json={"to": [{"email": "you@example.com"}], "text": "Hallo"},
    )
    assert answer.status_code == 200


def test_an_upload_above_the_limit_is_a_page(ui: TestClient, account_id: str) -> None:
    form = ui.get(f"/ui/accounts/{account_id}/compose").text
    answer = ui.post(
        f"/ui/accounts/{account_id}/compose",
        data={"csrf_token": csrf_of(form), "to": "bob@example.org", "do": "send"},
        files=[("attachments", ("big.bin", b"x" * LIMIT, "application/octet-stream"))],
    )
    assert answer.status_code == 413
    assert "larger than" in answer.text
    assert answer.headers["content-type"].startswith("text/html")


# --- requests a minute --------------------------------------------------------


def limited(
    settings: Settings, services: Services, signed_in: int, anonymous: int
) -> tuple[TestClient, Seconds]:
    """A client of an app whose limits run on a clock the test moves."""
    app = create_app(settings, services)
    clock = Seconds(0.0)
    app.state.request_limits = RequestLimits(signed_in, anonymous, clock)
    return TestClient(app), clock


def refusals(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage() for r in caplog.records if r.name.endswith("http.rate_limited")
    ]


def test_a_token_gets_a_burst_of_half_its_minute_then_waits(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client, clock = limited(settings, services, signed_in=4, anonymous=0)
    token = bearer_for(services)
    assert [client.get("/v1/me", headers=token).status_code for _ in range(2)] == [
        200,
        200,
    ]
    answer = client.get("/v1/me", headers=token)
    assert answer.status_code == 429
    assert answer.headers["Retry-After"] == "15"
    assert answer.json()["error"]["code"] == "rate_limited"
    # Refused again, logged once.
    assert client.get("/v1/me", headers=token).status_code == 429
    assert len(refusals(caplog)) == 1
    assert (
        "sent too many requests, the last to /v1/me from testclient"
        in (refusals(caplog)[0])
    )
    assert "limited to 4 a minute, refused for 15 seconds" in refusals(caplog)[0]
    # Another token has a bucket of its own.
    assert client.get("/v1/me", headers=bearer_for(services)).status_code == 200
    clock.now += 15
    assert client.get("/v1/me", headers=token).status_code == 200


def test_a_limit_that_engages_again_is_logged_again(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client, clock = limited(settings, services, signed_in=2, anonymous=0)
    token = bearer_for(services)
    for _ in range(2):
        assert client.get("/v1/me", headers=token).status_code == 200
        assert client.get("/v1/me", headers=token).status_code == 429
        assert client.get("/v1/me", headers=token).status_code == 429
        clock.now += 30
    assert len(refusals(caplog)) == 2


def test_a_caller_that_keeps_on_above_its_rate_is_told_of_once(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    app = create_app(settings, services)
    clock = Seconds(0.0)
    app.state.request_limits = RequestLimits(0, 30, clock)
    with TestClient(app) as client:

        def answers(seconds: int) -> set[int]:
            found = set()
            for _ in range(seconds * 2):
                found.add(client.get("/ui/login").status_code)
                clock.now += 0.5
            return found

        # Two a second for two minutes, four times what passes.
        assert answers(120) == {200, 429}
        assert len(refusals(caplog)) == 1
        # A burst of 15 is whole again after 30 seconds.
        clock.now += 30
        assert answers(20) == {200, 429}
        assert len(refusals(caplog)) == 2
    records = services.audit.list_activity(ADMIN, limit=50).items
    assert [r.activity for r in records].count("http.rate_limited") == 2


def test_a_client_without_a_credential_counts_by_its_address(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    assert client.get("/ui/login").status_code == 200
    page = client.get("/ui/login")
    assert page.status_code == 429
    assert page.headers["Retry-After"] == "30"
    assert page.headers["content-type"].startswith("text/html")
    assert "Too many requests" in page.text
    assert client.get("/nothing-here").json()["error"]["code"] == "rate_limited"
    assert refusals(caplog) == [
        "someone sent too many requests, the last to /ui/login from testclient: "
        "limited to 2 a minute, refused for 30 seconds"
    ]
    # A health check and a signed-in caller from the same address pass.
    assert client.get("/health").status_code == 200
    assert client.get("/v1/me", headers=bearer_for(services)).status_code == 200


def test_a_bearer_outside_the_api_counts_by_the_address(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    token = bearer_for(services)
    old = {"headers": token, "follow_redirects": False}
    assert client.get("/docs", **old).status_code == 307
    assert client.get("/docs", **old).status_code == 429


def test_a_wrong_token_is_left_to_the_sign_in_throttle(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=2, anonymous=0)
    bearer_for(services)  # a service without users answers 503
    wrong = {"Authorization": "Bearer nope"}
    assert [client.get("/v1/me", headers=wrong).status_code for _ in range(10)] == [
        401
    ] * 10
    assert client.get("/v1/me", headers=wrong).status_code == 429


@pytest.mark.parametrize(
    "authorization",
    ["Basic " + "YWRtaW46c2VjcmV0", "Bearer", "Bearer ", "Token nope", "Bearer nope"],
)
def test_any_other_authorization_counts_by_the_address(
    settings: Settings, services: Services, authorization: str
) -> None:
    """Only a valid token takes a request off the address's count."""
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    token = bearer_for(services)
    claimed = {"Authorization": authorization}
    assert client.get("/v1/me", headers=claimed).status_code == 401
    refused = client.get("/v1/me", headers=claimed)
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "30"
    assert refused.json()["error"]["code"] == "rate_limited"
    # A valid token from the same address passes.
    assert client.get("/v1/me", headers=token).status_code == 200


def test_a_path_under_the_api_that_checks_nothing_counts_by_the_address(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    token = bearer_for(services)
    assert client.get("/v1/nothing-here", headers=token).status_code == 404
    assert client.get("/v1/nothing-here", headers=token).status_code == 429


def test_another_scheme_counts_a_failure_of_the_address(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=0)
    bearer_for(services)
    basic = {"Authorization": "Basic " + "YWRtaW46c2VjcmV0"}
    answers = [client.get("/v1/me", headers=basic).status_code for _ in range(11)]
    assert answers == [401] * 10 + [429]


def test_a_ui_session_counts_as_signed_in(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client, clock = limited(settings, services, signed_in=4, anonymous=0)
    sign_in(client, *browser_admin(services))
    clock.now += 60
    assert [client.get("/ui").status_code for _ in range(2)] == [200, 200]
    page = client.get("/ui")
    assert page.status_code == 429
    assert page.headers["Retry-After"] == "15"
    [line] = refusals(caplog)
    assert line.startswith("admin (usr_")
    # Its files are not counted.
    assert client.get("/ui/static/css/app.css").status_code == 200


def test_a_sign_in_counts_by_its_address_whatever_session_it_carries(
    settings: Settings, services: Services
) -> None:
    """A step of a sign-in never reads the session it carries: with one,
    it would count nowhere, and each post runs a password hash."""
    client, clock = limited(settings, services, signed_in=0, anonymous=4)
    name, password = browser_admin(services)
    sign_in(client, name, password)
    clock.now += 60
    nonce = "n" * 20
    answers = []
    for _ in range(4):
        client.cookies.set("mailbox_ui_login", nonce, path="/ui")
        answers.append(
            client.post(
                "/ui/login",
                data={"name": name, "password": password, "nonce": nonce},
                follow_redirects=False,
            ).status_code
        )
    assert answers == [303, 303, 429, 429]
    assert client.get("/ui/login/code").status_code == 429
    assert client.get("/ui/oauth/microsoft/callback").status_code == 429


def test_every_operation_of_the_api_checks_the_credential() -> None:
    """The limit leaves a bearer token under /v1 to the route, so every
    route there must check it."""
    schema = create_app().openapi()
    unchecked = [
        f"{method} {path}"
        for path, operations in schema["paths"].items()
        if path.startswith(API_PREFIX)
        for method, operation in operations.items()
        if method in METHODS
        and operation["x-permission"] != permissions.LINK
        and {"bearerAuth": []} not in operation.get("security", [])
    ]
    assert unchecked == []


def test_zero_switches_a_limit_off() -> None:
    buckets = Buckets(0)
    assert all(buckets.take("a") is None for _ in range(1000))


def test_the_callers_are_capped() -> None:
    clock = Seconds(0.0)
    buckets = Buckets(2, clock, max_callers=2)
    assert buckets.take("a") is None
    assert buckets.take("a") is not None
    buckets.take("b")
    buckets.take("c")
    # "a" was forgotten and starts afresh.
    assert buckets.take("a") is None


def _live(**values: object) -> LiveSettings:
    """Running settings, the database their source, with ``values`` set."""
    live = LiveSettings(
        Settings(storage="memory"), InMemorySettingsRepository(), ActivityLog()
    )
    live.take_once()
    for name, value in values.items():
        live.set(name, value, HOST)
    return live


def test_the_limits_come_from_the_settings() -> None:
    live = _live(rate_limit_per_minute=7, rate_limit_anonymous_per_minute=3)
    made = RequestLimits.of(live)
    assert (made.signed_in.per_minute, made.anonymous.per_minute) == (7, 3)
    assert made.files.per_minute == 3 * limits.FILES_FACTOR
    live.set("rate_limit_anonymous_per_minute", 5, HOST)
    assert made.anonymous.per_minute == 5
    assert made.files.per_minute == 5 * limits.FILES_FACTOR


def test_a_changed_limit_applies_to_the_next_request(
    settings: Settings, services: Services
) -> None:
    live = services.settings.live
    live.take_once()
    live.set("rate_limit_per_minute", 2, HOST)
    app = create_app(settings, services)
    clock = Seconds(0.0)
    app.state.request_limits = RequestLimits(
        lambda: live.current().rate_limit_per_minute, 0, clock
    )
    client = TestClient(app)
    token = bearer_for(services)
    assert client.get("/v1/me", headers=token).status_code == 200
    assert client.get("/v1/me", headers=token).status_code == 429
    # A caller refused under the old number passes under a higher one.
    live.set("rate_limit_per_minute", 10, HOST)
    assert [client.get("/v1/me", headers=token).status_code for _ in range(5)] == [
        200
    ] * 5
    assert client.get("/v1/me", headers=token).status_code == 429
    # 0 switches it off while the service runs.
    live.set("rate_limit_per_minute", 0, HOST)
    assert {client.get("/v1/me", headers=token).status_code for _ in range(20)} == {200}


def test_a_lower_number_starts_every_caller_afresh() -> None:
    number = [4]
    buckets = Buckets(lambda: number[0], Seconds(0.0))
    assert [buckets.take("a") is None for _ in range(3)] == [True, True, False]
    number[0] = 2
    assert [buckets.take("a") is None for _ in range(2)] == [True, False]


# --- the files of a page -------------------------------------------------------

CSS = "/ui/static/css/app.css"
DOCS_FILE = "/ui/docs/static/docs.js"


def test_the_files_of_a_page_leave_the_steps_of_a_sign_in_their_tries(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=30)
    assert all(client.get(CSS).status_code == 200 for _ in range(15))
    assert client.get("/ui/login").status_code == 200


def test_the_files_of_a_page_have_a_limit_of_their_own(
    settings: Settings, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    client, clock = limited(settings, services, signed_in=0, anonymous=2)
    # Four times the requests without a credential: 8 a minute, 4 at once.
    assert [client.get(CSS).status_code for _ in range(5)] == [200] * 4 + [429]
    assert refusals(caplog) == [
        f"someone sent too many requests, the last to {CSS} from testclient: "
        "limited to 8 a minute, refused for 8 seconds"
    ]
    clock.now += 8
    assert client.get(CSS).status_code == 200


def test_an_address_out_of_requests_still_loads_the_files_of_a_page(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    assert [client.get("/ui/login").status_code for _ in range(2)] == [200, 429]
    assert client.get(CSS).status_code == 200


def test_the_files_of_the_docs_page_count_as_files(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    client.get("/ui/login")
    answer = client.get(DOCS_FILE, follow_redirects=False)
    assert answer.status_code != 429
    # The page and its files stay behind the sign-in.
    assert "docs.js" not in answer.text
    assert client.get("/ui/docs", follow_redirects=False).status_code == 429


def test_a_path_that_only_starts_like_the_files_counts_by_the_address(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    client.get("/ui/staticfoo")
    assert client.get("/ui/login").status_code == 429


def test_zero_lets_the_files_through_as_well(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=0)
    assert all(client.get(CSS).status_code == 200 for _ in range(100))


POLICY = ("content-security-policy", "cache-control", "referrer-policy")


def test_a_refusal_of_a_limit_carries_the_headers_of_its_front_end(
    settings: Settings, services: Services
) -> None:
    client, _ = limited(settings, services, signed_in=0, anonymous=2)
    page = client.get("/ui/login")
    refused = client.get("/ui/login")
    assert (page.status_code, refused.status_code) == (200, 429)
    client.app.state.request_limits = RequestLimits(0, 0)  # type: ignore[attr-defined]
    large = client.post("/ui/login", data={"name": "x" * limits.MAX_SIGN_IN_BODY})
    assert large.status_code == 413
    for name in POLICY:
        assert page.headers[name]
        assert refused.headers[name] == large.headers[name] == page.headers[name]
    client.app.state.request_limits = RequestLimits(0, 2)  # type: ignore[attr-defined]
    api = [client.get("/v1/me") for _ in range(2)][-1]
    assert api.status_code == 429
    assert api.headers["x-content-type-options"] == "nosniff"
    assert not [name for name in POLICY if name in api.headers]
