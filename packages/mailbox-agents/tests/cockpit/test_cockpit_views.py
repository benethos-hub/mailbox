"""What the pages of the cockpit read from the state files."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import pytest

from benethos_mailbox_agents.cockpit import listing, views
from benethos_mailbox_agents.errors import ServiceVersionError
from benethos_mailbox_agents.records import Headline, MessageRef
from benethos_mailbox_agents.runtime.review import Headlines
from benethos_mailbox_agents.store import Narrowed, Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, PROFILE, REF, filled, mailbox, newer, older


def test_the_files_of_the_folder_and_its_folders_are_found(tmp_path: Path) -> None:
    filled(tmp_path / "counting" / "counting.db")
    filled(tmp_path / "inquiries.db")
    filled(tmp_path / "other" / "counting.db")
    (tmp_path / "counting" / "counting.db.lock").write_text("")
    (tmp_path / "empty").mkdir()

    found = sources.found(tmp_path)

    assert [file.name for file in found] == [
        "counting",
        "inquiries",
        "other-counting",
    ]
    files = (sources.Files(tmp_path),)
    assert sources.find(files, "inquiries") == found[1]
    assert sources.find(files, "../inquiries") is None
    assert sources.found(tmp_path / "none") == []


def test_a_name_two_sources_find_is_shown_once(tmp_path: Path) -> None:
    filled(tmp_path / "one" / "counting.db")
    filled(tmp_path / "two" / "counting.db")
    places = (sources.Files(tmp_path / "one"), sources.Files(tmp_path / "two"))

    found = sources.every(places)

    assert [(file.name, file) for file in found] == [
        ("counting", sources.StateFile("counting", tmp_path / "one" / "counting.db"))
    ]


def test_every_file_is_a_row_and_none_is_an_error(tmp_path: Path) -> None:
    filled(tmp_path / "a" / "counting.db")
    older(tmp_path / "b" / "inquiries.db")
    (tmp_path / "broken.db").write_text("no database, but long enough\n" * 30)
    newer(tmp_path / "future.db")

    rows = {f.name: views.row(f, NOW) for f in sources.found(tmp_path)}

    assert sorted(rows) == ["broken", "counting", "future", "inquiries"]
    counting = rows["counting"]
    assert (counting.agent, counting.kind, counting.state) == (
        "counting",
        "classifier",
        "stopped",
    )
    assert ("done", 1) in {(c.name, c.count) for c in counting.counts}
    assert [(c.name, c.count) for c in counting.labels] == [("invoice", 1)]
    assert rows["inquiries"].state == "unreadable"
    assert "start the agent once" in (rows["inquiries"].problem or "")
    assert rows["broken"].state == "unreadable"
    assert "broken.db" in (rows["broken"].problem or "")
    assert str(tmp_path) not in (rows["broken"].problem or "")
    assert "schema version 99" in (rows["future"].problem or "")


@pytest.mark.parametrize(
    ("age", "state"), [(60, "healthy"), (3600, "silent")], ids=["fresh", "old"]
)
def test_a_running_writer_is_healthy_within_the_window_of_its_profile(
    tmp_path: Path, age: int, state: str
) -> None:
    path = filled(tmp_path / "counting.db")
    file = sources.StateFile("counting", path)

    with Store.open(path) as writer:
        writer.set_progress(NOW)
        assert views.row(file, NOW + timedelta(seconds=age)).state == state
    assert views.row(file, NOW).state == "stopped"


def test_without_a_profile_a_running_writer_says_so(tmp_path: Path) -> None:
    path = filled(tmp_path / "counting.db", profile=None)

    with Store.open(path) as writer:
        writer.set_progress(NOW)
        found = views.row(sources.StateFile("counting", path), NOW)

    assert (found.state, found.agent, found.facts) == ("no profile yet", "counting", ())


def test_an_agent_this_version_does_not_know_is_named(tmp_path: Path) -> None:
    path = filled(tmp_path / "x.db", PROFILE.model_copy(update={"agent": "gone"}))

    assert (
        views.row(sources.StateFile("x", path), NOW).kind == "unknown to this version"
    )


async def test_a_subject_is_escaped_and_without_a_service_only_ids_show(
    tmp_path: Path,
) -> None:
    file = sources.StateFile("counting", filled(tmp_path / "counting.db"))

    shown = (await listing.results(file, mailbox, limit=10)).items
    bare = (await listing.results(file, None, limit=10)).items

    assert shown[0].subject == "Your invoice\\x1b[2J <script>alert(1)</script>"
    assert shown[0].sender == "Billing\\u202e <billing@example.org>"
    assert (bare[0].subject, bare[0].sender) == (None, None)
    assert (bare[0].account_id, bare[0].message_id, bare[0].label) == (
        "acc1",
        "m1",
        "invoice",
    )


async def test_one_message_shows_its_evidence_steps_and_actions(tmp_path: Path) -> None:
    file = sources.StateFile("counting", filled(tmp_path / "counting.db"))

    found = await views.message(file, REF, None)
    gone = await views.message(file, REF.model_copy(update={"message_id": "m9"}), None)

    assert found is not None
    assert gone is None
    assert [quote.quote for quote in found.evidence] == [
        "Your invoice\\x1b[2J <script>alert(1)</script>"
    ]
    assert [step.step for step in found.steps] == ["decision"]
    assert [(a.action, a.executed) for a in found.result.actions] == [
        ("add_keyword", False)
    ]


class _Failing:
    """An instance whose state fails with an error of the agents' own."""

    name = "failing"

    def open(self) -> Store:
        raise ServiceVersionError("the state was written by another version")

    def stopped(self) -> bool:
        return False


def test_any_error_of_the_agents_is_a_row_with_its_reason() -> None:
    found = views.row(_Failing(), NOW)

    assert found.state == "unreadable"
    assert found.problem == "the state was written by another version"


def test_two_files_never_share_a_name(tmp_path: Path) -> None:
    filled(tmp_path / "a.db")
    filled(tmp_path / "x-a.db")
    filled(tmp_path / "x" / "a.db")

    found = sources.found(tmp_path)

    assert [file.name for file in found] == ["a", "x-a", "x-a-2"]
    assert len(sources.every((sources.Files(tmp_path),))) == 3


@pytest.mark.parametrize(
    ("executed", "made", "ended", "end"),
    [
        (True, "job1", None, "waiting"),
        (True, "job1", "sent", "sent"),
        (True, "job1", "failed", "failed"),
        (True, "job1", "unknown", "unclear"),
        (True, "job1", "cancelled", "cancelled"),
        (True, "job1", "gone", "gone"),
        (False, None, "unknown", "unclear"),
        (False, None, None, None),
    ],
)
async def test_a_send_shows_how_it_ended(
    tmp_path: Path,
    executed: bool,
    made: str | None,
    ended: str | None,
    end: str | None,
) -> None:
    path = filled(tmp_path / "forwarding.db")
    with Store.open(path) as store:
        row = store.add_action(
            REF,
            action="send_forward",
            argument="inline:books@example.org",
            before={},
            stage="full",
            executed=False,
            now=NOW,
        )
        if executed:
            store.mark_action_executed(row, made=made)
        if ended:
            store.end_action(row, ended)
    file = sources.StateFile("forwarding", path)

    found = await views.message(file, REF, None)

    assert found is not None
    send = [a for a in found.result.actions if a.action == "send_forward"]
    assert [a.end for a in send] == [end]
    assert all(
        a.end is None for a in found.result.actions if a.action != "send_forward"
    )


async def test_the_fields_of_a_row_are_cut_and_escaped(tmp_path: Path) -> None:
    fields = {"gist": "<b>" + "x" * 200, "amount": "12 EUR"}
    file = sources.StateFile("x", filled(tmp_path / "x.db", fields=fields))
    plain = sources.StateFile("counting", filled(tmp_path / "counting.db"))

    found = await listing.results(file, None, limit=10)
    none = await listing.results(plain, None, limit=10)

    shown = found.items[0].fields
    assert found.fields and not none.fields
    assert shown.startswith("amount: 12 EUR · gist: <b>xxx")
    assert shown.endswith("x…")
    assert len(shown) == views.FIELDS_SHOWN
    assert none.items[0].fields == ""


class _Asked:
    """A mailbox service that keeps which messages it was asked for."""

    def __init__(self) -> None:
        self.refs: list[MessageRef] = []

    async def headline(self, ref: MessageRef) -> Headline:
        raise AssertionError("one by one is not how a list asks")

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        self.refs += refs
        return {}


def _three(path: Path) -> Path:
    """The state file of :func:`filled` with two more messages taken up
    after it, m2 decided without a keyword, m3 pending."""
    filled(path)
    with Store.open(path) as store:
        for number in (2, 3):
            store.enqueue(
                MessageRef(account_id="acc1", message_id=f"m{number}"),
                NOW - timedelta(minutes=4 - number),
            )
        store.set_state(MessageRef(account_id="acc1", message_id="m2"), "decided", NOW)
    return path


async def test_a_filter_reaches_the_store_and_the_service_sees_the_page_alone(
    tmp_path: Path,
) -> None:
    file = sources.StateFile("x", _three(tmp_path / "x.db"))
    asked = _Asked()

    @asynccontextmanager
    async def service() -> AsyncIterator[Headlines]:
        yield asked

    first = await listing.results(file, service, limit=2)
    last = await listing.results(
        file, service, limit=2, narrowed=Narrowed(before=first.older)
    )
    kept = await listing.results(
        file, None, limit=10, narrowed=Narrowed(keyword="agent-counted")
    )
    bare = await listing.results(
        file, None, limit=10, narrowed=Narrowed(no_keyword=True)
    )

    assert [item.message_id for item in first.items] == ["m3", "m2"]
    assert first.count == 3 and first.older is not None
    assert [item.message_id for item in last.items] == ["m1"]
    assert last.older is None
    assert [ref.message_id for ref in asked.refs] == ["m3", "m2", "m1"]
    assert [item.message_id for item in kept.items] == ["m1"] and kept.count == 1
    assert [item.message_id for item in bare.items] == ["m2"]
    assert [(c.name, c.count) for c in first.keywords] == [("agent-counted", 1)]
    assert [(c.name, c.count) for c in first.labels] == [("invoice", 1)]


@pytest.mark.parametrize(
    "narrowed", [Narrowed(keyword="agent-none"), Narrowed(label="none")]
)
async def test_a_keyword_or_label_the_state_does_not_hold_is_refused(
    tmp_path: Path, narrowed: Narrowed
) -> None:
    file = sources.StateFile("x", filled(tmp_path / "x.db"))

    with pytest.raises(listing.NotAChoiceError):
        await listing.results(file, None, limit=10, narrowed=narrowed)
