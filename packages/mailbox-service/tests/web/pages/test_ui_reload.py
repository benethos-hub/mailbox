"""The parts of a page that reload their state by themselves: what they
answer, and that a reload does not keep a session alive."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.auth.signin import SignedIn
from benethos_mailbox_service.web.pages.session import (
    COOKIE,
    IDLE,
    RELOAD_HEADER,
    Left,
    SessionStore,
)

from ...ui_helpers import signed_in

NOW = datetime(2026, 12, 15, 12)
SIGNED = SignedIn(user_id="usr_a", must_change=False, stamp=NOW)
RELOAD = {RELOAD_HEADER: "1"}
# What marks a part that reloads itself, as the macro reloads writes it.
POLL = (
    'hx-trigger="every 30s, reload" hx-swap="outerHTML" '
    f'hx-headers=\'{{"{RELOAD_HEADER}": "1"}}\' data-reload'
)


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
        "/ui/login?next=/ui/accounts%3Fstatus%3Dconnected&notice=ended"
    )


def test_the_accounts_table_reloads_itself_with_its_filter(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get("/ui/accounts?status=connected").text
    assert (
        '<div id="accounts-table" hx-get="/ui/accounts?status=connected" ' + POLL
    ) in page
    part = ui.get("/ui/accounts?status=connected", headers=RELOAD).text.strip()
    assert part.startswith('<div id="accounts-table" hx-get=')
    assert part.endswith("</div>")
    assert f'href="/ui/accounts/{account_id}"' in part
    assert "<html" not in part and 'class="filter-bar"' not in part
    other = ui.get("/ui/accounts?address=nobody", headers=RELOAD).text
    assert "No account matches." in other


def test_the_service_card_reloads_itself(ui: TestClient) -> None:
    page = ui.get("/ui").text
    assert '<div id="service-card" hx-get="/ui" ' + POLL in page
    part = ui.get("/ui", headers=RELOAD).text.strip()
    assert part.startswith('<div id="service-card" hx-get="/ui"')
    assert "<dt>Sync worker</dt>" in part
    assert "Your accounts" not in part and "<html" not in part


def test_no_card_reloads_for_whom_may_not_see_the_state(
    services: Services, account_id: str
) -> None:
    reader = signed_in(services, Grant(accounts=[account_id], allow=["mail.read"]))
    assert 'id="service-card"' not in reader.get("/ui").text
    assert reader.get("/ui", headers=RELOAD).text.strip() == ""


def test_a_reload_leaves_a_message_for_the_next_whole_page(ui: TestClient) -> None:
    store: SessionStore = ui.app.state.ui_sessions  # type: ignore[attr-defined]
    session = store.get(ui.cookies[COOKIE], used=False)
    assert session is not None
    store.keep_left(session, Left(message="Saved for the page."))
    assert "Saved for the page." not in ui.get("/ui/accounts", headers=RELOAD).text
    assert "Saved for the page." in ui.get("/ui/accounts").text
