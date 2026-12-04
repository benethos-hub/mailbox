"""The topics of the list of categorization: what a topic and how far it goes
may be, and the version of a list with them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from benethos_mailbox_agents.agents import categorization as categorization_agent
from benethos_mailbox_agents.agents.categorization.dimensions import Category, Dimension
from benethos_mailbox_agents.agents.categorization.lists import list_digest
from benethos_mailbox_agents.agents.categorization.schema import answer_for, system_for
from benethos_mailbox_agents.contract import load_prompt

from .categorization_helpers import dimension, groups, refused

TOPIC = "Mail about the project Alpha: the offer and the weekly status"


def _topical(**extra: Any) -> dict[str, Any]:
    return {"name": "Alpha", "keyword": "agent-projects-alpha", "topic": TOPIC, **extra}


@pytest.mark.parametrize(
    ("entries", "says"),
    [
        (
            [{"name": "A", "keyword": "agent-a"}],
            "group 'A': a group names senders, a topic",
        ),
        (
            [
                {
                    "name": "A",
                    "keyword": "agent-a",
                    "senders": ["a@b.example"],
                    "by_topic": "act",
                }
            ],
            "'A': by_topic is gone",
        ),
        ([_topical(by_topic="record")], "'Alpha': by_topic is gone"),
        ([_topical(topic="")], "group 'Alpha': a topic is not empty"),
        ([_topical(topic=f" {TOPIC}")], "no space at its ends"),
        ([_topical(topic="x" * 301)], "group 'Alpha': a topic has at most 300"),
        ([_topical(topic=f"{TOPIC}\nand more")], "group 'Alpha': a topic is one line"),
        ([_topical(topic=f"{TOPIC}\x07")], "a topic is one line"),
        ([_topical(topic=f"{TOPIC}\u2028more")], "a topic is one line"),
        ([_topical(topic=7)], "topic"),
        (
            [_topical(name="Al\npha")],
            "the name of a group with a topic is one line",
        ),
        (
            [
                _topical(senders=["*@client.example"]),
                {"name": "B", "keyword": "agent-b", "senders": ["*@client.example"]},
            ],
            "group 'B', sender 1 is named by group 'Alpha' as well",
        ),
        (
            [
                {"name": "B", "keyword": "agent-b", "senders": ["*@client.example"]},
                _topical(senders=["*@client.example"]),
            ],
            "group 'Alpha', sender 1 is named by group 'B' as well",
        ),
        (
            [
                {"name": f"G{n}", "keyword": f"agent-g{n}", "topic": f"Topic {n}"}
                for n in range(51)
            ],
            "more than 50 groups have a topic",
        ),
    ],
)
def test_a_wrong_topic_says_what_is_wrong(
    tmp_path: Path, entries: list[dict[str, Any]], says: str
) -> None:
    refused(tmp_path, entries, says)


def test_a_group_may_name_a_topic_alone() -> None:
    found = groups(_topical()).groups[0]

    assert (found.senders, found.topic) == ((), TOPIC)


def test_groups_with_a_topic_may_share_a_sender() -> None:
    found = groups(
        _topical(senders=["*@client.example"]),
        {
            "name": "Beta",
            "keyword": "agent-projects-beta",
            "senders": ["*@client.example"],
            "topic": "Mail about the project Beta: the migration of the shop",
        },
    )

    assert [g.name for g in found.groups] == ["Alpha", "Beta"]


def test_fifty_groups_may_have_a_topic() -> None:
    found = groups(
        *(
            {"name": f"G{n}", "keyword": f"agent-g{n}", "topic": f"Topic {n}"}
            for n in range(50)
        )
    )

    assert len(found.groups) == 50


def test_a_name_without_a_topic_is_not_held_to_one_line() -> None:
    entry = {"name": "Al\npha", "keyword": "agent-a", "senders": ["a@b.example"]}

    assert groups(entry).groups[0].name == "Al\npha"


def test_a_topic_changes_the_version() -> None:
    plain = {"name": "Alpha", "keyword": "agent-alpha", "senders": ["*@client.example"]}
    versions = {
        list_digest(groups(plain)),
        list_digest(groups({**plain, "topic": TOPIC})),
        list_digest(groups({**plain, "topic": TOPIC + " too"})),
    }

    assert len(versions) == 3


BETA = "Mail about the project Beta: the migration of the shop"


@pytest.fixture
def mixed() -> Dimension:
    return dimension(
        {"name": "Bank", "keyword": "agent-bank", "senders": ["*@bank-one.example"]},
        _topical(senders=["*@client.example"]),
        {
            "name": "Beta",
            "keyword": "agent-projects-beta",
            "senders": ["*@client.example"],
            "topic": BETA,
        },
        {"name": "Hosting", "keyword": "agent-hosting", "senders": ["*@host.example"]},
        {
            "name": "Hosting Two",
            "keyword": "agent-hosting-two",
            "senders": ["bill*@host.example"],
            "topic": "Mail about the second hosting contract",
        },
        {
            "name": "Applications",
            "keyword": "agent-applications",
            "topic": "Applications",
        },
    )


def _names(found: tuple[Category, ...]) -> list[str]:
    return [category.name for category in found]


def test_one_group_by_its_sender_leaves_the_choice_to_the_code(
    mixed: Dimension,
) -> None:
    assert mixed.candidates("service@bank-one.example") == ()


def test_groups_alike_by_their_sender_each_with_a_topic_are_the_choice(
    mixed: Dimension,
) -> None:
    assert _names(mixed.candidates("office@client.example")) == ["Alpha", "Beta"]


def test_groups_alike_one_without_a_topic_leave_no_choice(mixed: Dimension) -> None:
    assert mixed.candidates("billing@host.example") == ()


@pytest.mark.parametrize(
    "address", ["stranger@elsewhere.example", "", None, "a" * 330 + "@client.example"]
)
def test_no_group_by_the_sender_leaves_every_group_with_a_topic(
    mixed: Dimension, address: str | None
) -> None:
    assert _names(mixed.candidates(address)) == [
        "Alpha",
        "Beta",
        "Hosting Two",
        "Applications",
    ]


def test_a_list_without_a_topic_never_asks_a_model() -> None:
    listed = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["*@a.example"]},
        {"name": "B", "keyword": "agent-b", "senders": ["x*@a.example", "x@b.example"]},
    )

    assert not listed.topical
    for address in ("x@a.example", "x@b.example", "x@c.example", None):
        assert listed.candidates(address) == ()


def test_a_list_with_a_topic_may_ask_a_model(mixed: Dimension) -> None:
    assert mixed.topical


def test_a_group_is_found_by_its_name(mixed: Dimension) -> None:
    found = mixed.named("Beta")

    assert found is not None and found.topic == BETA
    assert mixed.named("beta") is None
    assert mixed.named("none") is None


def test_the_system_text_names_each_group_to_choose_from_in_a_line(
    mixed: Dimension,
) -> None:
    prompt = load_prompt(categorization_agent.__name__, "system", "v1")
    choice = mixed.candidates("office@client.example")

    text = system_for(prompt, choice)

    assert text.startswith(prompt.rstrip("\n"))
    tail = text[len(prompt.rstrip("\n")) :].strip().splitlines()
    assert tail == [f"- Alpha: {TOPIC}", f"- Beta: {BETA}"]
    for other in ("Hosting Two", "Applications", "Bank"):
        assert other not in text


def test_the_answer_names_a_group_to_choose_from_or_none() -> None:
    answer = answer_for(("Alpha", "Beta"))

    assert answer.model_validate({"group": "Beta", "quote": "q"}).model_dump() == {
        "group": "Beta",
        "quote": "q",
    }
    assert answer.model_validate({"group": "none", "quote": ""})
    for wrong in ({"group": "Bank", "quote": "q"}, {"group": "Beta"}):
        with pytest.raises(ValidationError):
            answer.model_validate(wrong)
    with pytest.raises(ValidationError):
        answer.model_validate({"group": "Beta", "quote": "q", "folder": "Bank"})
