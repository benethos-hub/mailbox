"""The times and numbers of the UI's sessions while the service runs
(docs/mailbox-service/concept/settings.md): each is read when it is used,
so a change applies to the sessions there are, and what was given an end
keeps it."""

from __future__ import annotations

from datetime import datetime, timedelta

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.auth.signin import SignedIn
from benethos_mailbox_service.web.pages.session import SessionStore

NOW = datetime(2026, 9, 24, 12)
SIGNED = SignedIn(user_id="usr_a", must_change=False, stamp=NOW)


def test_a_changed_session_time_applies_to_the_sessions_there_are() -> None:
    now = [NOW]
    idle = [timedelta(hours=8)]
    store = SessionStore(clock=lambda: now[0], idle=lambda: idle[0])
    near = store.create(SIGNED).id
    now[0] += timedelta(hours=1)
    # Shorter: a session unused for longer ends at its next request.
    idle[0] = timedelta(minutes=30)
    assert store.get(near) is None
    kept = store.create(SIGNED).id
    now[0] += timedelta(minutes=29)
    # Longer: one near its end lives on.
    idle[0] = timedelta(hours=2)
    now[0] += timedelta(minutes=30)
    assert store.get(kept) is not None


def test_fewer_sessions_a_user_end_the_oldest_at_the_next_sign_in() -> None:
    now = [NOW]
    most = [3]
    store = SessionStore(clock=lambda: now[0], per_user=lambda: most[0])
    made = []
    for _ in range(3):
        made.append(store.create(SIGNED).id)
        now[0] += timedelta(seconds=1)
    most[0] = 1
    # Nobody's session ends at once.
    assert all(store.get(session_id) is not None for session_id in made)
    newest = store.create(SIGNED).id
    assert [store.get(session_id) for session_id in made] == [None, None, None]
    assert store.get(newest) is not None


def test_a_secret_shown_once_keeps_the_time_it_was_given() -> None:
    now = [NOW]
    minutes = [timedelta(minutes=5)]
    store = SessionStore(clock=lambda: now[0], shown_once=lambda: minutes[0])
    session = store.get(store.create(SIGNED).id)
    assert session is not None
    store.keep_once(session, "before", "value")
    minutes[0] = timedelta(minutes=1)
    store.keep_once(session, "after", "value")
    assert session.once["before"].until == NOW + timedelta(minutes=5)
    assert session.once["after"].until == NOW + timedelta(minutes=1)


def test_the_idle_time_comes_from_the_settings(services: Services) -> None:
    now = [NOW]
    store = SessionStore(clock=lambda: now[0], idle=timedelta(minutes=5))
    session_id = store.create(SIGNED).id
    now[0] += timedelta(minutes=6)
    assert store.get(session_id) is None
    app = create_app(services.settings.live.start, services)
    _changed(services, session_idle_hours=0.5)
    assert app.state.ui_sessions.idle == timedelta(minutes=30)


def test_the_session_limits_come_from_the_settings(services: Services) -> None:
    sessions = create_app(services.settings.live.start, services).state.ui_sessions
    _changed(services, session_max_hours=12, sessions_per_user=5, shown_once_minutes=2)
    assert sessions.max_age == timedelta(hours=12)
    assert sessions.per_user == 5
    now = [NOW]
    store = SessionStore(clock=lambda: now[0], shown_once=lambda: timedelta(minutes=2))
    session = store.get(store.create(SIGNED).id)
    assert session is not None
    store.keep_once(session, "key", "value")
    assert session.once["key"].until == NOW + timedelta(minutes=2)


def _changed(services: Services, **values: object) -> None:
    """``values`` set on the running settings, the database their source."""
    live = services.settings.live
    live.take_once()
    if live.now().source != "database":
        live.import_settings(HOST, overwrite=False)
    for name, value in values.items():
        live.set(name, value, HOST)
