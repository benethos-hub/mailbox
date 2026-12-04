"""Instances of categorization that hand a message on by keywords: the
recognizer keyword, the sign of an instance that is done, and an
instance that waits for a keyword:
docs/mailbox-agents/concept/categorization-chain.md."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.cli import main
from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.runtime.readiness import start

from ...agents_helpers import settings
from .categorization_chain_helpers import (
    Scripted,
    categorization,
    context,
    decided,
    message,
    plain,
)


def kinds(**extra: Any) -> dict[str, Any]:
    """A list that reads the keywords an earlier instance set."""
    return {
        **extra,
        "dimensions": [
            {
                "name": "partner",
                "categories": [
                    {"name": "Bank", "keywords": ["agent-partner-bank"]},
                    {
                        "name": "Bank invoice",
                        "keywords": ["agent-partner-bank", "agent-invoice"],
                        "then": [{"keyword": "agent-bank-invoice"}],
                    },
                    {"name": "Telco", "keywords": ["agent-partner-telco"]},
                ],
            }
        ],
    }


@pytest.mark.parametrize(
    ("keywords", "label", "match"),
    [
        (["agent-partner-bank"], "Bank", "keyword"),
        (["Agent-Partner-Bank", "agent-invoice"], "Bank invoice", "keyword"),
        (["agent-invoice"], "none", "none"),
        ([], "none", "none"),
        (["agent-partner-bank", "agent-partner-telco"], "none", "ambiguous"),
    ],
)
async def test_the_recognizer_keyword_reads_the_keywords_a_message_carries(
    tmp_path: Path, keywords: list[str], label: str, match: str
) -> None:
    model = Scripted()

    found = await decided(
        categorization(tmp_path, kinds()),
        message("a@x.example", keywords=keywords),
        model,
    )

    assert (found.label, found.details["match"], found.source) == (
        label,
        match,
        "baseline",
    )
    assert model.asked == []


def test_a_list_of_keywords_alone_asks_no_model(tmp_path: Path) -> None:
    assert not categorization(tmp_path, kinds()).asks_model()


async def test_with_mark_done_the_sign_is_set_also_for_none(tmp_path: Path) -> None:
    agent = categorization(tmp_path, kinds(mark_done=True))
    found = message("a@x.example")
    decision = await decided(agent, found, Scripted())

    requests = await agent.effect(decision, found, context(Scripted()))

    assert decision.label == "none"
    assert plain(requests) == [("add_keyword", "agent-categorized", False)]


async def test_with_mark_done_the_sign_comes_after_the_keywords(
    tmp_path: Path,
) -> None:
    agent = categorization(tmp_path, kinds(mark_done=True))
    found = message("a@x.example", keywords=["agent-partner-bank", "agent-invoice"])
    decision = await decided(agent, found, Scripted())

    requests = await agent.effect(decision, found, context(Scripted()))

    assert plain(requests) == [
        ("add_keyword", "agent-bank-invoice", False),
        ("add_keyword", "agent-categorized", False),
    ]


async def test_without_mark_done_there_is_no_sign(tmp_path: Path) -> None:
    agent = categorization(tmp_path, kinds())
    for keywords in (["agent-partner-bank"], ["agent-partner-bank", "agent-invoice"]):
        found = message("a@x.example", keywords=keywords)
        decision = await decided(agent, found, Scripted())

        requests = await agent.effect(decision, found, context(Scripted()))

        assert ("add_keyword", "agent-categorized", False) not in plain(requests)


def test_its_own_keyword_is_one_it_may_set_with_mark_done_alone(
    tmp_path: Path,
) -> None:
    assert "agent-categorized" not in categorization(tmp_path, kinds()).keywords()
    marking = categorization(tmp_path, kinds(mark_done=True))
    assert "agent-categorized" in marking.keywords()


# -- finding 16: no circles --------------------------------------------------------


def _instances(tmp_path: Path, lists: dict[str, dict[str, Any]]) -> list[str]:
    """For ``check``: each list with a settings file of its own, as
    ``categorization/<name>=<file>``."""
    found = []
    for name, listed in lists.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(listed), encoding="utf-8")
        env = tmp_path / f"{name}.env"
        env.write_text(f"MAILBOX_AGENTS_CATEGORIZATION_FILE={path}\n", encoding="utf-8")
        found.append(f"categorization/{name}={env}")
    return found


def circle_lists(tmp_path: Path, closed: bool) -> list[str]:
    """A sets agent-x and waits for agent-y, B sets agent-y and waits for
    agent-x when ``closed``, for agent-z when not."""
    lists = {}
    for name, sets, waits in (
        ("a", "agent-x", "agent-y"),
        ("b", "agent-y", "agent-x" if closed else "agent-z"),
    ):
        lists[name] = {
            "on": {"keywords": [waits]},
            "dimensions": [
                {
                    "name": "kind",
                    "categories": [
                        {
                            "name": "Any",
                            "keywords": [waits],
                            "then": [{"keyword": sets}],
                        }
                    ],
                }
            ],
        }
    return _instances(tmp_path, lists)


CIRCLE = "a circle: categorization/a -> categorization/b -> categorization/a"


@pytest.mark.parametrize(("closed", "code"), [(True, 1), (False, 0)])
def test_the_command_check_finds_a_circle_of_lists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], closed: bool, code: int
) -> None:
    lists = circle_lists(tmp_path, closed)

    assert main(["check", *lists]) == code

    out = capsys.readouterr().out
    if closed:
        assert CIRCLE in out
        assert out.count("a circle") == 1
    else:
        assert "2 agents, no circle found" in out


def _signs(mark_done: bool) -> dict[str, dict[str, Any]]:
    """Two lists, each waiting for the sign of the other."""
    category = {
        "name": "Any",
        "keywords": ["agent-q"],
        "then": [{"keyword": "agent-r"}],
    }
    waits_for_b = {
        "on": {"keywords": ["agent-categorized-b"]},
        "mark_done": mark_done,
        "dimensions": [{"name": "kind", "categories": [category]}],
    }
    waits_for_a = {**waits_for_b, "on": {"keywords": ["agent-categorized-a"]}}
    return {"a": waits_for_b, "b": waits_for_a}


def test_the_sign_of_an_instance_closes_a_circle_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", *_instances(tmp_path, _signs(mark_done=True))]) == 1

    assert CIRCLE in capsys.readouterr().out


def test_without_mark_done_an_instance_sets_no_sign_to_close_a_circle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its sign is a note: no instance sets it, a person may."""
    assert main(["check", *_instances(tmp_path, _signs(mark_done=False))]) == 0

    out = capsys.readouterr().out
    assert "a circle" not in out
    assert (
        "note: categorization/a waits for agent-categorized-b, which none of "
        "the agents named sets"
    ) in out


def test_a_list_waiting_for_its_own_keyword_does_not_start(tmp_path: Path) -> None:
    listed = {
        "on": {"keywords": ["agent-categorized-*"]},
        "dimensions": [
            {"name": "kind", "categories": [{"name": "Any", "keywords": ["agent-q"]}]}
        ],
    }
    path = tmp_path / "self.json"
    path.write_text(json.dumps(listed), encoding="utf-8")

    with pytest.raises(ConfigError, match="waits for the agent's own keyword"):
        start(
            Categorization,
            settings(
                categorization_file=path,
                instance="self",
                service_url="https://mailbox.example.test",
                service_token="t",
            ),
        )
