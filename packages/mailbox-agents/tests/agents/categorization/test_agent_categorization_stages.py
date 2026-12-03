"""The chain of categorization through the runtime: the keywords of its list,
and the stage of each entry of ``then``:
docs/mailbox-agents/concept/agent-categorization.md."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.categorization.actions import (
    ACTIONS,
    held_by_stage,
)
from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.categorization.lists import read_chain
from benethos_mailbox_agents.contract import Action

from ...agents_fake import wire_message
from ...agents_helpers import Wired, actions, mail, run, settings, wired


def listed(first_stage: str | None = None, second_stage: str | None = None) -> Any:
    first: dict[str, Any] = {"keyword": "agent-hosting"}
    second: dict[str, Any] = {"keyword": "agent-hosting-paid"}
    if first_stage:
        first["stage"] = first_stage
    if second_stage:
        second["stage"] = second_stage
    return {
        "dimensions": [
            {
                "name": "partner",
                "categories": [
                    {
                        "name": "Hosting",
                        "senders": ["*@hosting.example"],
                        "then": [first, second],
                    }
                ],
            }
        ]
    }


# The version of the list with the former word of the middle stage, pinned.
VERSION = "list-a0072e03dde6"


def agent(tmp_path: Path, chain: Any, stage: str = "full") -> Categorization:
    path = tmp_path / "categorization.json"
    path.write_text(json.dumps(chain), encoding="utf-8")
    return Categorization(settings(stage=stage, categorization_file=path))


@pytest.fixture
async def stage_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        found.service.add(
            wire_message("hosting", sender="billing@hosting.example"), change=None
        )
        yield found


async def test_the_keywords_of_the_list_are_set_and_nothing_moved(
    stage_world: Wired, tmp_path: Path
) -> None:
    assert await run(stage_world, "hosting", agent(tmp_path, listed())) == "done"

    found = mail(stage_world, "hosting")
    assert found["folder_ids"] == ["inbox"]
    assert found["keywords"] == ["agent-hosting", "agent-hosting-paid"]
    assert actions(stage_world, "hosting") == [
        ("add_keyword", "agent-hosting", True),
        ("add_keyword", "agent-hosting-paid", True),
    ]


async def test_an_entry_in_shadow_is_recorded_while_the_agent_acts_in_full(
    stage_world: Wired, tmp_path: Path
) -> None:
    chain = listed(first_stage="shadow")

    assert await run(stage_world, "hosting", agent(tmp_path, chain)) == "done"

    assert mail(stage_world, "hosting")["keywords"] == ["agent-hosting-paid"]
    assert actions(stage_world, "hosting") == [
        ("add_keyword", "agent-hosting", False),
        ("add_keyword", "agent-hosting-paid", True),
    ]


async def test_in_suggest_the_keywords_are_set(
    stage_world: Wired, tmp_path: Path
) -> None:
    sorter = agent(tmp_path, listed(), stage="suggest")

    assert await run(stage_world, "hosting", sorter) == "done"

    found = mail(stage_world, "hosting")
    assert found["folder_ids"] == ["inbox"]
    assert found["keywords"] == ["agent-hosting", "agent-hosting-paid"]


@pytest.mark.parametrize("word", ["suggest", "keyword"])
async def test_a_keyword_whose_entry_says_suggest_is_set_in_full(
    stage_world: Wired, tmp_path: Path, word: str
) -> None:
    """keyword, the word of the middle stage before 2026-11-27, ranks as
    suggest, which sets a keyword."""
    chain = listed(second_stage=word)

    assert await run(stage_world, "hosting", agent(tmp_path, chain)) == "done"

    assert mail(stage_world, "hosting")["keywords"] == [
        "agent-hosting",
        "agent-hosting-paid",
    ]


def test_an_entry_keeps_its_stage_as_written_so_the_version_stays() -> None:
    """A list written with the former word keeps the version it had, so no
    message is decided anew for the change of word."""
    chain = listed(second_stage="keyword")

    assert read_chain(chain).version == VERSION
    assert read_chain(listed(second_stage="suggest")).version != VERSION


# What an entry of each stage holds of the actions of the chain, as the
# table of the chain says: a keyword from suggest on. keyword is the former
# word of suggest.
HOLDS = {
    "shadow": {Action.ADD_KEYWORD},
    "suggest": set(),
    "keyword": set(),
    "full": set(),
}


@pytest.mark.parametrize("stage", sorted(HOLDS))
def test_a_stage_of_an_entry_holds_what_the_table_says(stage: Any) -> None:
    for action in {p for chained in ACTIONS.values() for p in chained.primitives}:
        assert held_by_stage(stage, action) == (action in HOLDS[stage]), action
