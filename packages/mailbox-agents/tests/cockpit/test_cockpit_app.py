"""The pages of the cockpit, its sign-in and the headers of its answers."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit import listing, security, views
from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.cockpit.templates import STATIC_DIR, TEMPLATE_DIR
from benethos_mailbox_agents.errors import (
    ConfigError,
    MailboxUnavailableError,
    StateFileError,
)
from benethos_mailbox_agents.records import Headline, MessageRef, StepResult
from benethos_mailbox_agents.runtime.review import Headlines
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, REF, SECRET, filled, signed_in

PAGES = (
    "/",
    "/agents/counting",
    "/agents/counting/messages/acc1/m1",
    "/days/2026-11-27",
)


def _nonce(client: TestClient) -> str:
    found = re.search(r'name="nonce" value="([^"]+)"', client.get("/login").text)
    assert found is not None
    return found[1]


@pytest.mark.parametrize("path", PAGES)
def test_without_a_session_every_page_leads_to_the_sign_in(
    client: TestClient, path: str
) -> None:
    answer = client.get(path)

    assert (answer.status_code, answer.headers["location"]) == (303, "/login")


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_no_page_of_the_framework_is_served(client: TestClient, path: str) -> None:
    """Neither without a session nor with one: the pages the framework
    adds by itself would load what they show from another host."""
    assert client.get(path).status_code in (303, 404)
    signed_in(client)

    answer = client.get(path)

    assert answer.status_code == 404
    assert "swagger" not in answer.text.lower()
    assert "openapi" not in answer.text.lower()


def test_the_right_secret_signs_in_and_the_pages_show(client: TestClient) -> None:
    signed_in(client)

    overview = client.get("/")
    agents = client.get("/agents")
    instance = client.get("/agents/counting")
    message = client.get("/agents/counting/messages/acc1/m1")

    assert overview.status_code == agents.status_code == 200
    assert instance.status_code == message.status_code == 200
    assert '<a href="/agents">1 agent is stopped.</a>' in overview.text
    assert 'href="/agents/counting"' in agents.text
    assert "classifier" in agents.text
    assert "agent-counted" in instance.text
    assert "Billing\\u202e &lt;billing@example.org&gt;" in instance.text
    assert "Your invoice\\x1b[2J &lt;script&gt;alert(1)&lt;/script&gt;" in message.text
    assert "<script>" not in message.text
    assert client.get("/login").headers["location"] == "/"


def test_a_wrong_secret_is_refused_and_counted(
    client: TestClient, cockpit: Cockpit
) -> None:
    for _ in range(security.LIMIT):
        answer = client.post(
            "/login", data={"secret": "wrong", "nonce": _nonce(client)}
        )
        assert answer.headers["location"] == "/login?notice=wrong"

    held = client.post("/login", data={"secret": SECRET, "nonce": _nonce(client)})

    assert '<div class="notice err" role="alert">Too many failed' in held.text
    assert held.status_code == 429
    assert "Try again in 15 minutes" in held.text
    assert int(held.headers["retry-after"]) == 15 * 60
    assert client.get("/").status_code == 303


def test_a_page_outside_the_frame_has_one_heading_and_one_main(
    client: TestClient,
) -> None:
    """The sign-in and an error page, as the pages of the service."""
    sign_in = client.get("/login").text
    signed_in(client)
    error = client.get("/agents/nobody")

    assert error.status_code == 404
    for page, heading in ((sign_in, "Sign in to the cockpit"), (error.text, "")):
        assert page.count("<h1>") == page.count("<main ") == 1
        assert f"<h1>{heading}" in page
        assert "<h2" not in page


def test_a_sign_in_that_failed_is_said_as_an_error(client: TestClient) -> None:
    def said(notice: str) -> str:
        return client.get(f"/login?notice={notice}").text

    error = '<div class="notice err" role="alert">'
    assert f"{error}That secret is not" in said("wrong")
    assert f"{error}The form was too old" in said("expired")
    assert '<div class="notice" role="status">You are signed out' in said("out")


def test_a_sign_in_without_the_nonce_of_its_form_is_refused(client: TestClient) -> None:
    _nonce(client)

    answer = client.post("/login", data={"secret": SECRET, "nonce": "other"})

    assert answer.headers["location"] == "/login?notice=expired"
    assert client.get("/").status_code == 303


def test_signing_out_needs_the_token_of_the_session(client: TestClient) -> None:
    signed_in(client)
    token = re.search(r'name="token" value="([^"]+)"', client.get("/").text)
    assert token is not None

    assert client.post("/logout", data={"token": "other"}).status_code == 403
    out = client.post("/logout", data={"token": token[1]})

    assert out.headers["location"] == "/login?notice=out"
    assert client.get("/").status_code == 303


@pytest.mark.parametrize("path", ["/login", "/", "/static/css/app.css", "/nowhere"])
def test_the_headers_stand_on_every_answer(client: TestClient, path: str) -> None:
    signed_in(client)

    answer = client.get(path)

    policy = answer.headers["content-security-policy"]
    assert "script-src 'none'" in policy and "frame-ancestors 'none'" in policy
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["referrer-policy"] == "same-origin"
    static = path.startswith("/static/")
    assert answer.headers["cache-control"] == ("no-cache" if static else "no-store")


@pytest.mark.parametrize(
    "path",
    [
        "/agents/nobody",
        "/agents/..%2Fcounting",
        "/agents/counting/messages/acc1/m9",
        "/nowhere",
    ],
)
def test_what_is_not_there_is_a_page_of_html(client: TestClient, path: str) -> None:
    signed_in(client)

    answer = client.get(path)

    assert answer.status_code == 404
    assert answer.headers["content-type"].startswith("text/html")
    assert "nobody" not in answer.text and "m9" not in answer.text


def test_a_state_the_store_does_not_know_is_refused(client: TestClient) -> None:
    signed_in(client)

    answer = client.get("/agents/counting?state=<b>")

    assert answer.status_code == 400
    assert "&lt;b&gt;" not in answer.text and "<b>" not in answer.text


def test_no_page_holds_a_script_a_style_or_the_secret(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    shown = [client.get("/login").text]
    signed_in(client)
    shown += [client.get(path).text for path in PAGES]

    for page in shown:
        assert "<script" not in page and "style=" not in page
        assert SECRET not in page
    assert SECRET not in caplog.text


def test_no_template_marks_text_as_safe_or_loads_from_elsewhere() -> None:
    loaded = re.compile(r'\b(?:src|href|srcset)="(?:https?:)?//', re.I)
    for template in TEMPLATE_DIR.rglob("*.html"):
        text = template.read_text(encoding="utf-8")
        assert not re.search(r"\|\s*safe\b", text), template.name
        assert not loaded.search(text), template.name
        assert "<script" not in text and "style=" not in text, template.name


def test_every_class_a_template_names_is_styled() -> None:
    css = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")
    styled = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))
    unstyled = {
        f"{template.name}: {name}"
        for template in TEMPLATE_DIR.rglob("*.html")
        for names in re.findall(r'class="([^"{}]*)"', template.read_text("utf-8"))
        for name in names.split()
        if name not in styled
    }

    assert not unstyled, sorted(unstyled)


def test_the_sessions_end_when_idle_or_too_old() -> None:
    sessions = security.Sessions()
    first = sessions.start(NOW)
    second = sessions.start(NOW)

    assert sessions.get(first.id, NOW + timedelta(hours=7)) is first
    assert sessions.get(second.id, NOW + timedelta(hours=9)) is None
    assert sessions.get(first.id, NOW + timedelta(hours=14)) is first
    assert sessions.get(first.id, NOW + timedelta(hours=25)) is None
    assert sessions.get(None, NOW) is None


class _Away:
    async def headline(self, ref: MessageRef) -> Headline:
        raise MailboxUnavailableError("the mailbox service did not answer")

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        raise MailboxUnavailableError("the mailbox service did not answer")


@asynccontextmanager
async def _away() -> AsyncIterator[Headlines]:
    yield _Away()


@asynccontextmanager
async def _misconfigured() -> AsyncIterator[Headlines]:
    raise ConfigError("MAILBOX_AGENTS_SERVICE_URL is http://: set it to https://")
    yield _Away()  # pragma: no cover


@pytest.mark.parametrize("factory", [_away, _misconfigured])
def test_a_mailbox_service_that_does_not_answer_leaves_the_ids(
    client: TestClient, cockpit: Cockpit, factory: Any
) -> None:
    cockpit.mailbox = factory
    signed_in(client)

    instance = client.get("/agents/counting")
    message = client.get("/agents/counting/messages/acc1/m1")

    for answer in (instance, message):
        assert answer.status_code == 200
        assert "script-src 'none'" in answer.headers["content-security-policy"]
        assert "The mailbox service did not answer" in answer.text
    assert ">m1<" in instance.text
    assert "billing@example.org" not in instance.text + message.text


def test_a_state_that_fails_after_its_row_is_a_page_with_the_reason(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing(*args: object, **kwargs: object) -> list[object]:
        raise StateFileError("the state file could not be read")

    monkeypatch.setattr(listing, "collect", failing)
    monkeypatch.setattr(views, "entry", failing)
    signed_in(client)

    instance = client.get("/agents/counting")
    message = client.get("/agents/counting/messages/acc1/m1")

    for answer in (instance, message):
        assert answer.status_code == 200
        assert "the state file could not be read" in answer.text
        assert "script-src 'none'" in answer.headers["content-security-policy"]


def test_an_error_no_page_expects_is_a_page_with_the_headers(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def failing(*args: object, **kwargs: object) -> object:
        raise RuntimeError("Your invoice of the mail")

    monkeypatch.setattr(views, "row", failing)
    signed_in(client)
    caplog.set_level(logging.INFO)

    answer = client.get("/")

    assert answer.status_code == 500
    assert answer.headers["content-type"].startswith("text/html")
    assert "script-src 'none'" in answer.headers["content-security-policy"]
    assert answer.headers["cache-control"] == "no-store"
    assert "cockpit failed to answer a page: RuntimeError" in caplog.text
    assert "Your invoice" not in caplog.text + answer.text


def test_a_decision_of_a_newer_version_is_a_page_without_it(
    client: TestClient,
    cockpit: Cockpit,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        store.add_step(
            REF,
            StepResult(
                step="decision",
                prompt_version="v9",
                model="newer-model",
                result={"label": "invoice", "source": "model", "flavour": "Hello Ann"},
                at=NOW,
            ),
            "alias",
        )
    signed_in(client)
    caplog.set_level(logging.DEBUG)

    instance = client.get("/agents/counting")
    message = client.get("/agents/counting/messages/acc1/m1")

    assert instance.status_code == message.status_code == 200
    assert "Hello Ann" not in instance.text + message.text + caplog.text


def test_the_message_page_says_how_a_send_ended(
    client: TestClient, tmp_path: Path
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        row = store.add_action(
            REF,
            action="send_forward",
            argument="inline:books@example.org",
            before={},
            stage="full",
            executed=False,
            now=NOW,
        )
        store.mark_action_executed(row, made="job1")
        store.end_action(row, "sent")
    signed_in(client)

    message = client.get("/agents/counting/messages/acc1/m1")
    instance = client.get("/agents/counting")

    assert "<td>yes, sent</td>" in message.text
    assert ">Forward sent inline:books@example.org, sent</span>" in instance.text
    assert "<td>Forward sent</td>" in message.text


@pytest.mark.parametrize("ended", ["failed", None])
def test_a_forward_not_sent_does_not_read_sent(
    client: TestClient, tmp_path: Path, ended: str | None
) -> None:
    """Carried out, a forward was given to the outbox: it reads as sent
    once it was, as the overview counts it."""
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        row = store.add_action(
            REF,
            action="send_forward",
            argument="inline:books@example.org",
            before={},
            stage="full",
            executed=False,
            now=NOW,
        )
        store.mark_action_executed(row, made="job1")
        if ended is not None:
            store.end_action(row, ended)
    signed_in(client)

    message = client.get("/agents/counting/messages/acc1/m1").text
    instance = client.get("/agents/counting").text

    assert "Forward sent" not in message and "Forward sent" not in instance
    assert "<td>Send forward</td>" in message


def test_the_message_page_says_why_an_action_was_held(
    client: TestClient, tmp_path: Path
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        store.add_action(
            REF,
            action="add_keyword",
            argument="agent-bank",
            before=[],
            stage="full",
            executed=False,
            now=NOW,
            held="sender_check",
        )
    signed_in(client)

    message = client.get("/agents/counting/messages/acc1/m1").text

    assert "<td>no, recorded: the sender check did not pass</td>" in message


def test_the_column_of_fields_shows_only_where_a_row_has_fields(
    tmp_path: Path,
) -> None:
    filled(
        tmp_path / "summarizing" / "summarizing.db",
        fields={"gist": "<script>alert(1)</script> an offer"},
    )
    found = Cockpit(
        places=(sources.Files(tmp_path),),
        secret=SECRET,
        mailbox=None,
        now=lambda: NOW,
    )

    with TestClient(make_app(found), follow_redirects=False) as client:
        signed_in(client)
        page = client.get("/agents/summarizing").text

    assert "<th>Fields</th>" in page
    assert "gist: &lt;script&gt;alert(1)&lt;/script&gt; an offer" in page
    assert "<script>alert" not in page


def test_without_fields_there_is_no_column(client: TestClient) -> None:
    signed_in(client)

    assert "<th>Fields</th>" not in client.get("/agents/counting").text


def test_the_message_page_links_to_the_mail_in_the_service_when_it_is_set(
    tmp_path: Path,
) -> None:
    filled(tmp_path / "counting.db")
    odd = MessageRef(account_id="acc 1", message_id="m/1?x")
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(odd, NOW)
    pages = {}
    for service_ui in (None, "https://mailbox.example.org"):
        cockpit = Cockpit(
            places=(sources.Files(tmp_path),),
            secret=SECRET,
            mailbox=None,
            now=lambda: NOW,
            service_ui=service_ui,
        )
        with TestClient(make_app(cockpit), follow_redirects=False) as client:
            signed_in(client)
            pages[service_ui] = client.get(
                "/agents/counting/messages/acc%201/m%2F1%3Fx"
            )

    linked = pages["https://mailbox.example.org"]
    assert linked.status_code == 200
    assert (
        '<a class="btn small" href="https://mailbox.example.org/ui/accounts/acc%201'
        '/mail/m%2F1%3Fx" rel="noreferrer">Open in the mailbox service</a>'
    ) in linked.text
    assert pages[None].status_code == 200
    assert "Open in the mailbox service" not in pages[None].text
    assert linked.headers["referrer-policy"] == "same-origin"
