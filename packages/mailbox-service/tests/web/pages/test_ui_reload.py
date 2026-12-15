"""The parts of a page that reload their state by themselves: what they
answer, and that a reload does not keep a session alive."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from benethos_mailbox_service.domain.auth.signin import SignedIn
from benethos_mailbox_service.web.pages.session import (
    COOKIE,
    IDLE,
    RELOAD_HEADER,
    SessionStore,
)

NOW = datetime(2026, 12, 15, 12)
SIGNED = SignedIn(user_id="usr_a", must_change=False, stamp=NOW)
RELOAD = {RELOAD_HEADER: "1"}


def test_a_session_whose_only_requests_were_reloads_runs_idle() -> None:
    now = [NOW]
    store = SessionStore(clock=lambda: now[0])
    session_id = store.create(SIGNED).id
    for _ in range(4):
        now[0] += IDLE / 3
        if store.get(session_id, used=False) is None:
            break
    assert now[0] - NOW > IDLE
    assert store.get(session_id, used=False) is None


def test_a_request_between_the_reloads_keeps_the_session() -> None:
    now = [NOW]
    store = SessionStore(clock=lambda: now[0])
    session_id = store.create(SIGNED).id
    now[0] += IDLE / 2
    assert store.get(session_id, used=False) is not None
    assert store.get(session_id) is not None
    now[0] += IDLE / 2 + timedelta(minutes=30)
    assert store.get(session_id, used=False) is not None


def _last_seen(ui: TestClient) -> datetime:
    store: SessionStore = ui.app.state.ui_sessions  # type: ignore[attr-defined]
    session = store.get(ui.cookies[COOKIE], used=False)
    assert session is not None
    return session.last_seen


def _idle_since(ui: TestClient, when: datetime) -> None:
    store: SessionStore = ui.app.state.ui_sessions  # type: ignore[attr-defined]
    session = store.get(ui.cookies[COOKIE], used=False)
    assert session is not None
    session.last_seen = when


def test_a_reload_through_the_ui_does_not_count_as_use(ui: TestClient) -> None:
    before = _last_seen(ui) - timedelta(hours=1)
    _idle_since(ui, before)
    assert ui.get("/ui/accounts", headers=RELOAD).status_code == 200
    assert _last_seen(ui) == before
    assert ui.get("/ui/accounts").status_code == 200
    assert _last_seen(ui) > before


def test_a_reload_after_the_session_ended_leads_to_the_sign_in(
    ui: TestClient,
) -> None:
    _idle_since(ui, _last_seen(ui) - IDLE - timedelta(minutes=1))
    answer = ui.get(
        "/ui/accounts?status=connected",
        headers={**RELOAD, "HX-Request": "true"},
        follow_redirects=False,
    )
    assert answer.status_code == 204
    assert answer.headers["HX-Redirect"] == (
        "/ui/login?next=/ui/accounts%3Fstatus%3Dconnected"
    )
