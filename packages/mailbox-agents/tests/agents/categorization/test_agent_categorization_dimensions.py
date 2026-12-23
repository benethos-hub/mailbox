"""The list of categorization with dimensions: how it is read, what it refuses,
and that a list of groups keeps its version:
docs/mailbox-agents/concept/agent-categorization.md."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.categorization.dimensions import (
    category_of,
    key,
)
from benethos_mailbox_agents.agents.categorization.lists import GROUP, load_chain
from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.records import Decision

from .categorization_chain_helpers import CHAIN, written


def chain(**changes: Any) -> dict[str, Any]:
    found = copy.deepcopy(CHAIN)
    found.update(changes)
    return found


def refused(tmp_path: Path, listed: dict[str, Any], says: str) -> str:
    """The list is refused with ``says``, and its message quotes no rule
    and no topic."""
    with pytest.raises(ConfigError, match="categorization.json") as raised:
        load_chain(written(tmp_path, listed))
    message = raised.value.message
    assert says in message
    for rule in ("*@bank.example", "*@hosting.example"):
        assert rule not in message
    assert "Invoices of a provider" not in message
    return message


def test_a_list_of_groups_is_one_dimension_with_its_keyword(
    tmp_path: Path,
) -> None:
    """Its version is the digest of the groups as read, as before the chain."""
    listed = {
        "groups": [
            {
                "name": "Hosting",
                "keyword": "agent-hosting",
                "senders": ["*@hosting.example"],
            }
        ]
    }

    found = load_chain(written(tmp_path, listed))

    assert found.version == "list-3a4be929d50e"
    assert [d.name for d in found.chain.dimensions] == [GROUP]
    category = found.chain.first.categories[0]
    assert [(s.action, s.params) for s in category.then] == [
        ("keyword", {"target": "agent-hosting"})
    ]
    assert found.chain.on.arrival == "inbox"


def test_a_list_of_dimensions_is_read(tmp_path: Path) -> None:
    found = load_chain(written(tmp_path))

    assert [d.name for d in found.chain.dimensions] == ["partner", "kind"]
    assert found.chain.dimensions[1].when == {"partner": ("Bank", "Hosting")}
    bank = found.chain.first.named("Bank")
    assert bank is not None
    assert [s.params["target"] for s in bank.then] == ["agent-bank"]
    assert found.chain.keywords() == {
        "agent-bank",
        "agent-hosting",
        "agent-invoice",
        "agent-notice",
    }
    assert found.version.startswith("list-")


def test_the_version_follows_the_list(tmp_path: Path) -> None:
    first = load_chain(written(tmp_path)).version
    changed = chain()
    changed["dimensions"][0]["categories"][0]["then"] = [{"keyword": "agent-bank-two"}]

    assert load_chain(written(tmp_path, changed)).version != first
    assert load_chain(written(tmp_path)).version == first


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda c: c.update(groups=[]), "groups or dimensions, not both"),
        (lambda c: c.update(dimensions=[]), "at least 1 item"),
        (
            lambda c: c["dimensions"].append(copy.deepcopy(c["dimensions"][0])),
            "two dimensions share the name 'partner'",
        ),
        (
            lambda c: c["dimensions"][1].update(name="label"),
            "a later dimension is not called 'label'",
        ),
        (
            lambda c: c["dimensions"][0].update(name="Partner"),
            "lower case letters",
        ),
        (
            lambda c: c["dimensions"][0].update(when={"kind": ["Invoice"]}),
            "when names no earlier dimension",
        ),
        (
            lambda c: c["dimensions"][1].update(when={"partner": ["Telco"]}),
            "when names a category 'partner' does not have",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][1].update(name="bank"),
            "two categories share the name 'bank'",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][1].update(
                senders=["*@bank.example"]
            ),
            "is named by group 'Bank' as well",
        ),
        (
            lambda c: c["dimensions"][1]["categories"][1].update(recognize="ledger"),
            "category 'Notice': recognize names no recognizer",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0].update(senders=[]),
            "a category names senders, a topic, keywords or a recognizer",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0]["then"].append(
                {"forward": "x"}
            ),
            "names no action of keyword",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0]["then"].append(
                {"move": "Elsewhere"}
            ),
            "move is gone: categorization moves no mail",
        ),
        (
            lambda c: c["dimensions"][1]["categories"][0]["then"].append(
                {"move_below": "Invoices"}
            ),
            "move_below is gone: categorization moves no mail",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0].update(priority=1),
            "'Bank': priority is gone",
        ),
        (
            lambda c: c["dimensions"][1]["categories"][0].update(by_topic="act"),
            "'Invoice': by_topic is gone",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0]["then"].append(
                {"keyword": "Bank"}
            ),
            "a keyword is agent-",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0]["then"].append(
                {"keyword": "agent-x", "move": "X"}
            ),
            "move is gone: categorization moves no mail",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0].update(folder="Bank"),
            "'Bank': a category names its keywords in then, not a folder",
        ),
        (
            lambda c: c["dimensions"][0]["categories"][0]["then"].__setitem__(
                0, {"keyword": "agent-bank", "stage": "most"}
            ),
            "'shadow', 'suggest' or 'full'",
        ),
    ],
)
def test_a_wrong_list_is_refused_with_its_place(
    tmp_path: Path, change: Any, says: str
) -> None:
    listed = chain()
    change(listed)

    refused(tmp_path, listed, says)


def test_more_than_four_dimensions_are_refused(tmp_path: Path) -> None:
    listed = chain()
    extra = {"name": "Other", "senders": ["*@other.example"]}
    listed["dimensions"] += [
        {"name": f"extra_{number}", "categories": [extra]} for number in range(3)
    ]

    refused(tmp_path, listed, "at most 4 dimensions")


def test_more_than_two_dimensions_asking_the_model_are_refused(
    tmp_path: Path,
) -> None:
    listed = chain()
    asking = copy.deepcopy(listed["dimensions"][1])
    asking.update(name="tone", when={})
    listed["dimensions"].append(asking)
    listed["dimensions"].append({**copy.deepcopy(asking), "name": "mood"})

    refused(tmp_path, listed, "at most 2 recognizers of a list ask the model")


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"on": {"keywords": ["agent-b*"]}}, "it would set itself off"),
        ({"on": {"keywords": ["Agent-X"]}}, "a keyword of on is lower case"),
        ({"on": {"arrival": None}}, "on names an arrival, keywords or both"),
        ({"mark_done": "yes"}, "mark_done: Input should be a valid boolean"),
        ({"on": {"arrival": "everywhere"}}, "'inbox' or 'folders'"),
    ],
)
def test_a_wrong_on_or_mark_done_is_refused_with_a_clear_message(
    tmp_path: Path, change: dict[str, Any], says: str
) -> None:
    refused(tmp_path, chain(**change), says)


def test_a_when_on_none_is_allowed(tmp_path: Path) -> None:
    listed = chain()
    listed["dimensions"][1]["when"] = {"partner": ["none"]}

    found = load_chain(written(tmp_path, listed))

    assert found.chain.dimensions[1].when == {"partner": ("none",)}


@pytest.mark.parametrize(
    "entry",
    [
        {"action": "move", "params": {"target": "Private/Health"}},
        {"action": "keyword", "params": {"target": "Not A Keyword"}},
        {"action": "keyword", "params": {}},
    ],
    ids=["move", "bad-keyword", "no-target"],
)
def test_an_entry_of_then_in_another_form_is_refused_at_the_start(
    tmp_path: Path, entry: dict[str, Any]
) -> None:
    listed = chain()
    listed["dimensions"][0]["categories"][0]["then"] = [entry]

    message = refused(tmp_path, listed, "names one action")

    assert "then.0" in message
    assert "Private/Health" not in message
    assert "Not A Keyword" not in message


def test_a_refusal_names_the_problem_without_the_lengths_it_leaves(
    tmp_path: Path,
) -> None:
    listed = chain()
    listed["dimensions"][0]["categories"] = [
        {"name": "Bank", "senders": ["*@bank.example"], "then": [{"paint": "red"}]}
    ]

    message = refused(tmp_path, listed, "names no action of")

    assert "at least 1 item" not in message


def test_a_dimension_is_read_from_a_decision_by_the_keys_state_files_hold(
    tmp_path: Path,
) -> None:
    """The first dimension by the label and keys of its own, a later one
    by its field and keys under its name."""
    dimensions = load_chain(written(tmp_path, CHAIN)).chain.dimensions
    first, later = dimensions[0], dimensions[1]
    decision = Decision(
        label="bank",
        fields={later.name: "invoice"},
        details={"match": "group", f"{later.name}.match": "topic"},
        source="model",
    )

    assert key(0, first, "match") == "match"
    assert key(1, later, "among") == f"{later.name}.among"
    assert category_of(decision, 0, first) == "bank"
    assert category_of(decision, 1, later) == "invoice"
    assert category_of(decision.model_copy(update={"fields": {}}), 1, later) is None
