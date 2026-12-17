"""The direct sends a stopped service left in progress: settled as
``unknown`` when the next service starts alone on the database, left as
they are beside another service, whose sends they may be."""

from __future__ import annotations

import logging
from pathlib import Path

import anyio
import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.assembly.lifecycle import serving
from benethos_mailbox_service.common.clock import utc_now
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import SendRecord


@pytest.fixture
def on_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MAILBOX_SERVICE_STORAGE", "sqlite")
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "file")
    monkeypatch.setenv(
        "MAILBOX_SERVICE_KEY_FILE", str(tmp_path / "secret" / "master.key")
    )
    return Settings(sync_interval=0)


def left(services: Services) -> None:
    """A direct send and an attempt of an outbox job, both in progress."""
    for name, job_id in (("direct", None), ("job", "obx_1")):
        services.repositories.sends.add(
            SendRecord(
                id=f"snd_{name}",
                created_at=utc_now(),
                user_id="usr_1",
                credential_id=None,
                account_id="acc_1",
                operation="send_message",
                recipients=["b@example.org"],
                outcome="sending",
                message_id_header=f"<{name}@example.org>",
                outbox_job_id=job_id,
            )
        )


def outcomes(services: Services) -> dict[str, tuple[str, str | None]]:
    found = services.repositories.sends.list("acc_1", limit=10, before=None)
    return {r.id: (r.outcome, r.error) for r in found}


async def test_a_send_left_in_progress_is_unknown_after_the_start(
    on_file: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    services = build_services(on_file)
    left(services)
    with caplog.at_level(logging.WARNING), anyio.fail_after(10):
        async with serving(services, on_file, None):
            assert outcomes(services) == {
                "snd_direct": ("unknown", "interrupted"),
                "snd_job": ("sending", None),
            }
    [line] = [r for r in caplog.records if r.name.endswith(".mailbox.interrupted")]
    assert line.levelno == logging.WARNING
    assert "found 1 direct send in progress" in line.getMessage()


async def test_beside_another_service_a_send_in_progress_stays(
    on_file: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    services = build_services(on_file)
    left(services)
    with caplog.at_level(logging.WARNING), anyio.fail_after(10):
        async with serving(services, on_file, None, held=False):
            assert outcomes(services)["snd_direct"] == ("sending", None)
    assert not [r for r in caplog.records if r.name.endswith(".mailbox.interrupted")]


async def test_a_start_with_nothing_left_says_nothing(
    on_file: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    services = build_services(on_file)
    with caplog.at_level(logging.DEBUG), anyio.fail_after(10):
        async with serving(services, on_file, None):
            pass
    assert not [r for r in caplog.records if r.name.endswith(".mailbox.interrupted")]
