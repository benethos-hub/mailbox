"""Every number of the settings has a largest value (decided 2026-12-22):
a larger one overflowed where a time was made of it, and for the days of
the audit nothing could take it back. Refused from the configuration, on
the host and on the page alike. And the numbers and names other modules
repeat, held to the settings."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from benethos_mailbox_service.common.retention import Retention
from benethos_mailbox_service.config import ACCOUNT_KINDS, Settings
from benethos_mailbox_service.data.models import ProviderType
from benethos_mailbox_service.data.protocols.http import post
from benethos_mailbox_service.data.providers import guard
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import HOST, ActivityLog, audit
from benethos_mailbox_service.domain.auth import lockouts, throttle
from benethos_mailbox_service.domain.changes import feed
from benethos_mailbox_service.domain.discovery import service as discovery
from benethos_mailbox_service.domain.mailbox import links, threads
from benethos_mailbox_service.domain.mailbox.outgoing import outbox, sending
from benethos_mailbox_service.domain.settings import CHANGEABLE, LiveSettings
from benethos_mailbox_service.domain.settings.kinds import bounds_of, setting_kind
from benethos_mailbox_service.domain.sync import threads as sync_threads
from benethos_mailbox_service.domain.sync import worker
from benethos_mailbox_service.domain.webhooks import delivery
from benethos_mailbox_service.errors import BadRequestError
from benethos_mailbox_service.web.pages import session

NUMBERS = sorted(
    name
    for name, field in Settings.model_fields.items()
    if setting_kind(field.annotation) in ("integer", "number")
)


@pytest.mark.parametrize("name", NUMBERS)
def test_a_number_over_its_largest_value_is_refused(name: str) -> None:
    largest = bounds_of(Settings.model_fields[name].metadata)["maximum"]
    over: Any = int(largest) + 1
    with pytest.raises(ValidationError):
        Settings.model_validate({"storage": "memory", name: over})
    if name not in CHANGEABLE:
        return
    live = LiveSettings(
        Settings(storage="memory"), InMemorySettingsRepository(), ActivityLog()
    )
    live.take_once()
    with pytest.raises(BadRequestError, match=name.upper()):
        live.set(name, over, HOST)


def test_the_largest_number_of_each_time_makes_one() -> None:
    now = datetime.now(UTC)
    days = bounds_of(Settings.model_fields["audit_days"].metadata)["maximum"]
    hours = bounds_of(Settings.model_fields["session_max_hours"].metadata)["maximum"]
    assert now - timedelta(days=days) < now < now + timedelta(hours=hours)


def test_days_past_the_first_date_keep_every_record() -> None:
    """As a version without the largest value stored them."""
    kept = Retention(999_999)
    removed: list[datetime] = []

    def remove(before: datetime) -> int:
        removed.append(before)
        return 0

    now = datetime.now(UTC)
    assert kept.purge(now, remove) is None
    assert removed == [datetime.min.replace(tzinfo=UTC)]
    assert not kept.due(now)


def test_the_kinds_of_account_are_those_of_the_data_layer() -> None:
    assert set(ACCOUNT_KINDS) == {kind.value for kind in ProviderType}


def test_the_defaults_other_modules_repeat_are_those_of_the_settings() -> None:
    """The assembly hands each of these modules the setting, so what it
    names itself serves a test that builds it by hand."""
    now = Settings(storage="memory")
    pace, retries = guard.CAUTIOUS, delivery.DEFAULT_RETRIES
    assert {
        "audit_days": audit.KEEP_DAYS,
        "audit_days of sends": sending.KEEP_DAYS,
        "sign_in_failures": throttle.LIMIT,
        "sign_in_failures of a name": lockouts.NAME_LIMIT,
        "sign_in_lockout_minutes": throttle.LOCKOUT,
        "sign_in_lockout_minutes as the window": throttle.WINDOW,
        "sign_in_lockout_minutes of a name": lockouts.NAME_WINDOW,
        "sign_in_name_wait": lockouts.NAME_LOCKOUT,
        "changes_days": feed.DEFAULT_DAYS,
        "discovery_per_minute": discovery.PER_USER,
        "link_seconds": links.LINK_SECONDS,
        "outbox_retry_hours": outbox.RETRY_HOURS,
        "thread_messages": threads.THREAD_MESSAGES,
        "thread_references": sync_threads.REFERENCES,
        "sync_watchers": worker.WATCHERS,
        "webhook_timeout": post.TIMEOUT,
        "webhooks": (retries.attempts, retries.first_retry, retries.longest_retry),
        "imap": (pace.per_minute, pace.burst, pace.attempts),
        "imap pauses": (pace.first_pause, pace.longest_pause),
        "session_idle_hours": session.IDLE,
        "session_max_hours": session.MAX_AGE,
        "sessions_per_user": session.PER_USER,
        "shown_once_minutes": session.SHOWN_ONCE,
    } == {
        "audit_days": now.audit_days,
        "audit_days of sends": now.audit_days,
        "sign_in_failures": now.sign_in_failures,
        "sign_in_failures of a name": now.sign_in_failures,
        "sign_in_lockout_minutes": timedelta(minutes=now.sign_in_lockout_minutes),
        "sign_in_lockout_minutes as the window": timedelta(
            minutes=now.sign_in_lockout_minutes
        ),
        "sign_in_lockout_minutes of a name": timedelta(
            minutes=now.sign_in_lockout_minutes
        ),
        "sign_in_name_wait": timedelta(seconds=now.sign_in_name_wait),
        "changes_days": now.changes_days,
        "discovery_per_minute": now.discovery_per_minute,
        "link_seconds": now.link_seconds,
        "outbox_retry_hours": now.outbox_retry_hours,
        "thread_messages": now.thread_messages,
        "thread_references": now.thread_references,
        "sync_watchers": now.sync_watchers,
        "webhook_timeout": now.webhook_timeout,
        "webhooks": (
            now.webhook_attempts,
            now.webhook_first_retry,
            now.webhook_longest_retry,
        ),
        "imap": (now.imap_requests_per_minute, now.imap_burst, now.imap_attempts),
        "imap pauses": (now.imap_first_pause, now.imap_longest_pause),
        "session_idle_hours": timedelta(hours=now.session_idle_hours),
        "session_max_hours": timedelta(hours=now.session_max_hours),
        "sessions_per_user": now.sessions_per_user,
        "shown_once_minutes": timedelta(minutes=now.shown_once_minutes),
    }
