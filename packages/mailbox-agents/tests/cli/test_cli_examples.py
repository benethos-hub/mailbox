"""The command ``examples rebuild``: the examples of an agent embedded anew
under the embedding model in use, beside no running worker."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.agents.categorization.alike import space_of
from benethos_mailbox_agents.agents.categorization.lists import read_chain
from benethos_mailbox_agents.cli import main, session
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.runtime.alike import shortened
from benethos_mailbox_agents.settings import PREFIX, load_settings
from benethos_mailbox_agents.store import Example, Store

from ..agents_fake import FakeService, wire_message
from ..agents_helpers import configure

LIST: dict[str, Any] = {
    "dimensions": [
        {
            "name": "kind",
            "alike": True,
            "categories": [
                {"name": "Invoice", "topic": "Invoices of a provider"},
                {"name": "Notice", "topic": "Notices of a provider"},
            ],
        }
    ]
}
SPACE = space_of(read_chain(LIST).chain.first)


def _embeddings(request: httpx.Request) -> httpx.Response:
    if not request.url.path.endswith("/embeddings"):
        return httpx.Response(404, json={"error": {"message": "no such path"}})
    return httpx.Response(
        200,
        json={
            "data": [{"embedding": [0.0, 3.0, 4.0]}],
            "model": "embedder-8b",
            "usage": {"prompt_tokens": 4},
        },
    )


@pytest.fixture
def listed(
    service: FakeService, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> FakeService:
    """The settings of categorization with a list that names alike, and
    a gateway that answers embeddings alone."""
    configure(monkeypatch)
    path = tmp_path / "categorization.json"
    path.write_text(json.dumps(LIST), encoding="utf-8")
    monkeypatch.setenv(f"{PREFIX}CATEGORIZATION_FILE", str(path))
    monkeypatch.setenv(f"{PREFIX}GATEWAY_URL", "https://gateway.example.test/v1")
    monkeypatch.setenv(f"{PREFIX}GATEWAY_KEY", "gateway-key")
    monkeypatch.setenv(f"{PREFIX}MODEL", "alias")
    monkeypatch.setenv(f"{PREFIX}EMBEDDING_MODEL", "embedder")
    monkeypatch.setitem(session.TRANSPORTS, "gateway", httpx.MockTransport(_embeddings))
    return service


def _state() -> Path:
    return session.state_file("categorization", load_settings())


def test_the_examples_are_embedded_anew(
    listed: FakeService, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["examples", "rebuild", "--agent", "categorization"]) == 0
    assert "0 rebuilt, 0 gone, 0 skipped, 0 left" in capsys.readouterr().out
    listed.add(wire_message("m1", subject="Your invoice"), change=None)
    with Store.open(_state()) as store:
        store.add_example(
            Example(
                ref=MessageRef(account_id="acc1", message_id="m1"),
                thread_id=None,
                space=SPACE,
                model="embedder-4b/3",
                value="Invoice",
                vector=shortened((1.0, 0.0, 0.0)),
                at=datetime(2026, 11, 1, tzinfo=UTC),
            )
        )

    assert main(["examples", "rebuild", "--agent", "categorization"]) == 0

    out = capsys.readouterr().out
    assert out.strip() == "categorization: 1 rebuilt, 0 gone, 0 skipped, 0 left"
    assert "invoice" not in out.lower()
    with Store.open(_state(), read_only=True) as store:
        [found] = store.examples(SPACE, "embedder-8b/3")
    assert found.value == "Invoice"


def test_it_is_refused_beside_a_running_worker(
    listed: FakeService, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["examples", "rebuild", "--agent", "categorization"]) == 0
    capsys.readouterr()

    with Store.open(_state()):
        assert main(["examples", "rebuild", "--agent", "categorization"]) == 2

    assert "one writer" in capsys.readouterr().err


def test_it_needs_an_embedding_model(
    listed: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(f"{PREFIX}EMBEDDING_MODEL")

    assert main(["examples", "rebuild", "--agent", "categorization"]) == 2

    assert "EMBEDDING_MODEL" in capsys.readouterr().err


def test_it_is_refused_by_a_service_of_another_version(
    listed: FakeService, capsys: pytest.CaptureFixture[str]
) -> None:
    listed.version = "0.99.0"

    assert main(["examples", "rebuild", "--agent", "categorization"]) == 2

    assert "the mailbox service runs '0.99.0'" in capsys.readouterr().err
    assert not any("/messages/" in r.url.path for r in listed.requests)


def test_an_agent_that_keeps_no_examples_says_so(
    service: FakeService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure(monkeypatch)
    monkeypatch.setenv(f"{PREFIX}EMBEDDING_MODEL", "embedder")

    assert main(["examples", "rebuild", "--agent", "counting"]) == 0

    assert capsys.readouterr().out.strip() == "counting: keeps no examples"
