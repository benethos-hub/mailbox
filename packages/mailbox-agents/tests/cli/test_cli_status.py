"""The command status: the list of an agent read once, and what it says
of an agent that sends or hands attachments on, and of a loop that
waits for its gateway."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from benethos_mailbox_agents.agents.categorization import agent as categorization_agent
from benethos_mailbox_agents.agents.categorization.lists import Listed
from benethos_mailbox_agents.cli import main, status
from benethos_mailbox_agents.contract import HandOverRule
from benethos_mailbox_agents.settings import DATA_DIR, PREFIX
from benethos_mailbox_agents.store import Store

from ..agents_fake import FakeService
from ..agents_helpers import Echo, configure


def test_status_reads_the_categorization_list_once(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    listed = tmp_path / "categorization.json"
    listed.write_text(
        '{"groups": [{"name": "A", "keyword": "agent-a", "senders": ["*@a.example"]}]}',
        encoding="utf-8",
    )
    configure(monkeypatch)
    monkeypatch.setenv(f"{PREFIX}ACCOUNTS", "acc1")
    monkeypatch.setenv(f"{PREFIX}CATEGORIZATION_FILE", str(listed))
    reads: list[Path] = []
    real = categorization_agent.load_chain

    def counted(path: Path) -> Listed:
        reads.append(path)
        return real(path)

    monkeypatch.setattr(categorization_agent, "load_chain", counted)

    assert main(["status"]) == 0

    assert "categorization 4: ready" in capsys.readouterr().out
    assert reads == [listed]


class Sending(Echo):
    """An agent that sends to one address: what status says of it."""

    def recipients(self) -> frozenset[str]:
        return frozenset({"books@example.org"})

    def sends_to(self) -> frozenset[str]:
        return frozenset({"books@example.org"})


def sending(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv(f"{PREFIX}ACCOUNTS", "acc1")
    monkeypatch.setenv(f"{PREFIX}GATEWAY_URL", "https://gateway.example.test/v1")
    monkeypatch.setenv(f"{PREFIX}GATEWAY_KEY", "gateway-key")
    monkeypatch.setenv(f"{PREFIX}MODEL", "alias")
    monkeypatch.setattr(status, "discover", lambda: {"echo": Sending})


RIGHTS = {
    "operations": ["create_draft", "send_draft", "list_outbox", "update_message"],
    "sending": [{"recipients": ["books@example.org"], "max_sends_per_day": 5}],
    "capabilities": ["drafts", "keywords", "sender_check"],
}


def test_status_says_an_agent_may_send_and_how_many(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sending(monkeypatch)
    service.me_accounts["acc1"] = RIGHTS

    assert main(["status"]) == 0

    out = capsys.readouterr().out
    assert "  sending from acc1: allowed, the grants 5 a day, the agent " in out
    assert "sender check" not in out
    assert "example.org" not in out


def test_status_says_why_an_agent_may_not_send_and_the_missing_check(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sending(monkeypatch)
    service.me_accounts["acc1"] = {
        **RIGHTS,
        "sending": [{"recipients": None, "max_sends_per_day": 5}],
        "capabilities": ["drafts", "keywords"],
    }

    assert main(["status"]) == 0

    out = capsys.readouterr().out
    assert "  sending from acc1: not allowed, a grant allows sending to anyone\n" in out
    assert "  sender check in acc1: none, nothing is sent: set its authserv_id" in out
    assert "example.org" not in out


def test_status_asks_nothing_of_an_agent_that_sends_to_nobody(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure(monkeypatch)
    monkeypatch.setattr(status, "discover", lambda: {"echo": Echo})

    assert main(["status"]) == 0

    assert "sending" not in capsys.readouterr().out
    assert not any(r.url.path == "/v1/me" for r in service.requests)


class Linking(Echo):
    """An agent whose rule hands the attachments of a mail on."""

    def hands_over(self) -> tuple[HandOverRule, ...]:
        return (HandOverRule(("agent-invoice",), "reader", (), ("attachments",)),)


def test_status_says_whether_an_agent_may_hand_attachments_on(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sending(monkeypatch)
    monkeypatch.setattr(status, "discover", lambda: {"echo": Linking})

    assert main(["status"]) == 0

    out = capsys.readouterr().out
    assert (
        "  attachments of acc1: not handed on, the user lacks share_attachment" in out
    )
    assert "sending from" not in out


def test_status_says_the_loop_waits_for_the_gateway_and_why(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure(monkeypatch)
    assert main(["run", "--agent", "counting"]) == 0
    since = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
    with Store.open(DATA_DIR / "counting.db") as store:
        store.set_waiting("budget_spent", since)
    capsys.readouterr()

    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert (
        "  waits for the gateway since 2026-12-04T09:00:00+00:00: "
        "the budget of its key is spent"
    ) in out

    with Store.open(DATA_DIR / "counting.db") as store:
        store.set_waiting("gateway_unavailable", since)
    assert main(["status"]) == 0
    assert "since 2026-12-04T09:00:00+00:00 (gateway_unavailable)" in (
        capsys.readouterr().out
    )

    with Store.open(DATA_DIR / "counting.db") as store:
        store.set_waiting("account_unavailable: acc2, acc3", since)
    assert main(["status"]) == 0
    assert (
        "waits for account acc2, acc3 since 2026-12-04T09:00:00+00:00, the others go on"
    ) in capsys.readouterr().out

    for code, said in (
        ("mailbox_unavailable", "waits for the mailbox service"),
        ("mailbox_refused", "tries a pass that fails"),
    ):
        with Store.open(DATA_DIR / "counting.db") as store:
            store.set_waiting(code, since)
        assert main(["status"]) == 0
        assert (
            f"  {said} since 2026-12-04T09:00:00+00:00 ({code})"
            in capsys.readouterr().out
        )

    with Store.open(DATA_DIR / "counting.db") as store:
        store.set_waiting(None, since)
    assert main(["status"]) == 0
    assert "waits for the gateway" not in capsys.readouterr().out
