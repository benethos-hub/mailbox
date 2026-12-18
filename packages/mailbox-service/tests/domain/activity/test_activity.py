"""Activities: the catalogue, the recorder, who acted and from where
(docs/mailbox-service/LOGGING.md sections 3, 6 and 7)."""

from __future__ import annotations

import logging
import re
import typing
from dataclasses import dataclass, fields
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_common.log.lines import SOURCE_WIDTH
from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.assembly.lifecycle import _loop
from benethos_mailbox_service.data.models import (
    Grant,
    OutgoingMessage,
    Recipient,
    SentMessage,
    User,
)
from benethos_mailbox_service.domain.activity import (
    WORKER,
    Activity,
    ActivityLog,
    Actor,
    Failure,
)
from benethos_mailbox_service.domain.activity.catalogue import http
from benethos_mailbox_service.domain.activity.catalogue import users as said
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import StorageError

from ...conftest import ADMIN, admin_bearer, memory_of
from ...source_helpers import REPOSITORY
from ...ui_helpers import post
from .activity_helpers import activities

NOW = datetime(2026, 9, 28, 10, 0, tzinfo=UTC)
LEVELS = {logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR}
# What no field of an activity may hold: a secret, the words of a mail,
# the addresses of its people, what a person typed to search.
FORBIDDEN_TYPES = {
    "SecretStr",
    "bytes",
    "Message",
    "MessageSummary",
    "DraftMessage",
    "OutgoingMessage",
    "AttachmentContent",
    "MessageFilter",
    "Recipient",
    "Address",
}
FORBIDDEN_NAMES = {"password", "secret", "plain", "subject", "body", "url", "query"}


# The packages of docs/REFACTORING.md section 4 that record, and the two
# areas beyond them (docs/mailbox-service/LOGGING.md 7.2).
AREAS = {
    "system",
    "auth",
    "users",
    "accounts",
    "connect",
    "discovery",
    "mailbox",
    "sync",
    "changes",
    "webhooks",
    "http",
}
NAME = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
# Section 7 of docs/mailbox-service/LOGGING.md, which is a file of its own.
LOGGING_MD = REPOSITORY / "docs" / "mailbox-service" / "logging" / "code.md"


def test_the_areas_are_the_packages_of_the_domain() -> None:
    assert {cls.area for cls in activities()} == AREAS


def test_each_name_is_unique_within_its_area() -> None:
    sources = [cls.source() for cls in activities()]
    assert len(sources) == len(set(sources))


def test_every_activity_is_listed_in_the_concept_and_nothing_else() -> None:
    """LOGGING.md 7.2 names every activity, and only those there are."""
    text = LOGGING_MD.read_text(encoding="utf-8")
    section = text.partition("### 7.2 Names")[2].partition("\n## ")[0]
    listed = set(re.findall(r"^\| `(\w+\.\w+)` \|", section, re.MULTILINE))
    assert listed == {f"{cls.area}.{cls.name}" for cls in activities()}


@pytest.mark.parametrize("cls", activities(), ids=lambda cls: cls.__name__)
def test_each_activity_has_a_level_a_line_and_no_secret(cls: type[Activity]) -> None:
    assert cls.area == cls.__module__.rpartition(".")[2]
    # Set in the class, not taken from its name (docs/mailbox-service/LOGGING.md 7.2).
    assert "name" in vars(cls), "each activity sets its name"
    assert NAME.fullmatch(cls.name), cls.name
    assert not cls.name.startswith(cls.area.rstrip("s") + "_"), "the area twice"
    assert len(cls.source()) <= SOURCE_WIDTH, cls.source()
    assert cls.level in LEVELS
    assert cls.says is not Activity.says, "says() writes the line"
    hints = typing.get_type_hints(cls)
    for field in fields(cls):
        shown = repr(hints[field.name])
        assert not any(name in shown for name in FORBIDDEN_TYPES), field
        assert not any(word in field.name for word in FORBIDDEN_NAMES), field


def test_an_actor_names_the_user_its_token_and_the_address() -> None:
    access = Access(
        "usr_1",
        "Claude Desktop",
        [],
        "tok_1",
        credential_name="laptop",
        source="10.0.0.9",
    )
    line = said.PasswordChanged(by=Actor.of(access)).line()
    assert (
        line
        == "Claude Desktop (usr_1, token laptop) changed its password from 10.0.0.9"
    )
    assert said.PasswordChanged(by=WORKER).line() == "the worker changed its password"


def test_the_recorder_writes_under_the_area_at_the_level(
    caplog: pytest.LogCaptureFixture,
) -> None:
    anna = User(id="usr_2", name="Anna")
    with caplog.at_level(logging.INFO):
        done = ActivityLog(lambda: NOW).record(
            said.UserDeleted(by=Actor.of(ADMIN), user=anna, webhooks=1)
        )
    assert done.at == NOW
    [record] = caplog.records
    assert record.name == "benethos_mailbox_service.activity.users.deleted"
    assert record.levelno == logging.INFO
    assert record.getMessage() == (
        "test admin (usr_test_admin) deleted user Anna (usr_2) and its 1 webhook"
    )


@dataclass(frozen=True, kw_only=True)
class _Broke(Failure):
    name = "broke"

    def says(self) -> str:
        return "broke"


def test_a_failure_of_ours_is_a_warning_without_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ActivityLog().record(_Broke(by=WORKER, error=StorageError("the disk is full")))
    [record] = caplog.records
    assert record.levelno == logging.WARNING and record.exc_info is None
    assert record.getMessage() == "the worker broke: the disk is full"


def test_any_other_failure_is_an_error_with_its_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        raise KeyError("a bug")
    except KeyError as exc:
        ActivityLog().record(_Broke(by=WORKER, error=exc))
    [record] = caplog.records
    assert record.levelno == logging.ERROR
    assert record.getMessage() == "the worker broke: KeyError"
    assert "KeyError: 'a bug'" in caplog.text


def test_on_failure_records_a_failure_of_ours_and_raises_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    log = ActivityLog()
    with (
        pytest.raises(StorageError),
        log.on_failure(lambda exc: _Broke(by=WORKER, error=exc)),
    ):
        raise StorageError("the disk is full")
    with (
        pytest.raises(KeyError),
        log.on_failure(lambda exc: _Broke(by=WORKER, error=exc)),
    ):
        raise KeyError("a bug is not ours to record")
    [record] = caplog.records
    assert record.getMessage() == "the worker broke: the disk is full"


def test_fail_quietly_records_any_failure_and_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with ActivityLog().fail_quietly(lambda exc: _Broke(by=WORKER, error=exc)):
        raise KeyError("a bug")
    [record] = caplog.records
    assert record.levelno == logging.ERROR


@dataclass(frozen=True, kw_only=True)
class _Costly(Activity):
    name = "costly"
    level = logging.DEBUG

    def says(self) -> str:
        raise AssertionError("built below its level")


def test_a_line_below_the_level_is_not_built(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        ActivityLog().record(_Costly(by=WORKER))
    assert not caplog.records


async def test_a_background_loop_that_ends_is_an_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def run() -> None:
        raise RuntimeError("the loop broke")

    with pytest.raises(RuntimeError):
        await _loop(ActivityLog(), WORKER, run, None)
    assert "ERROR" in caplog.text and "the worker ended: RuntimeError" in caplog.text
    # With a way to stop the server, that comes instead of the error.
    stops: list[str] = []
    await _loop(ActivityLog(), WORKER, run, stops.append)
    assert stops == ["a background loop ended, the service stopped"]


def test_a_caller_with_a_token_is_named_with_it_and_its_address(
    app_client: TestClient, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    doomed = services.users.create_user(ADMIN, "Doomed", [], [])
    with caplog.at_level(logging.INFO):
        answer = app_client.delete(
            f"/v1/users/{doomed.id}", headers=admin_bearer(services)
        )
    assert answer.status_code == 204
    line = next(
        r.getMessage() for r in caplog.records if "deleted user" in r.getMessage()
    )
    assert line.endswith(
        f", token tests) deleted user Doomed ({doomed.id}) and its 0 webhooks "
        "from testclient"
    )


def test_a_session_of_the_ui_names_its_address(
    ui: TestClient, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    doomed = services.users.create_user(ADMIN, "Doomed", [], [])
    with caplog.at_level(logging.INFO):
        post(ui, f"/ui/users/{doomed.id}/delete")
    assert f"deleted user Doomed ({doomed.id}) and its 0 webhooks from testclient" in (
        caplog.text
    )


async def test_a_sent_copy_the_adapter_could_not_keep_is_logged_by_the_domain(
    services: Services,
    account_id: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = memory_of(services, account_id)

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        return SentMessage(copy_error="the folder is over quota")

    monkeypatch.setattr(provider, "send", send)
    admin = Access("usr_x", "Anna", [Grant(accounts=["*"], allow=["admin"])])
    message = OutgoingMessage(to=[Recipient(email="you@example.com")], text="Hi")
    await services.mailbox.outgoing.send_message(admin, account_id, message)
    account = services.adapters.record(account_id)
    assert (
        f"Anna (usr_x) sent a message from {account.email} ({account_id}), but no "
        "copy is in the sent folder: the folder is over quota"
    ) in caplog.text
    assert "you@example.com" not in caplog.text


@pytest.mark.parametrize(
    "brk", ["\r\n", "\n", "\x0b", "\x1c", "\x85", "\u2028", "\x00"]
)
def test_a_name_with_a_line_break_stays_on_one_line(
    caplog: pytest.LogCaptureFixture, brk: str
) -> None:
    """A name a caller chose cannot forge a line of the log."""
    forged = User(id="usr_2", name=f"Anna{brk}2026-10-07 admin signed in")
    with caplog.at_level(logging.INFO):
        ActivityLog().record(
            said.UserDeleted(by=Actor.of(ADMIN), user=forged, webhooks=0)
        )
    [record] = caplog.records
    message = record.getMessage()
    assert message.splitlines() == [message]
    assert "\x00" not in message
    assert brk.encode("unicode_escape").decode() in message


@pytest.mark.parametrize(
    ("seconds", "said_why"),
    [
        (1, "limited to 4 a minute, refused for 1 second"),
        (15, "limited to 4 a minute, refused for 15 seconds"),
    ],
)
def test_a_limit_names_its_seconds_in_the_singular_and_the_plural(
    seconds: int, said_why: str
) -> None:
    limited = http.RequestsLimited(by=WORKER, path="/v1", per_minute=4, seconds=seconds)
    assert limited.why() == said_why
