"""The recognizer ``alike`` of categorization: the category earlier
decisions of the model gave to mails alike this one, without a model call,
and the examples a decision of the model leaves."""

from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.categorization.alike import (
    checked,
    space_of,
)
from benethos_mailbox_agents.agents.categorization.lists import read_chain
from benethos_mailbox_agents.agents.categorization.schema import render
from benethos_mailbox_agents.contract import (
    AlikeTerms,
    Context,
    Exemplar,
    Neighbour,
    Placed,
    Shown,
)
from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.llm.evidence import check
from benethos_mailbox_agents.records import Decision

from ...agents_helpers import settings
from .categorization_chain_helpers import (
    CHAIN,
    INVOICE,
    NOTICE,
    QUOTE,
    Scripted,
    decided,
    message,
    plain,
    written,
)

OTHER = "Letters of a person the owner knows"

ALIKE_CHAIN: dict[str, Any] = {
    "dimensions": [
        {
            "name": "kind",
            "alike": True,
            "categories": [
                {
                    "name": "Invoice",
                    "topic": INVOICE,
                    "then": [{"keyword": "agent-invoice"}],
                },
                {
                    "name": "Notice",
                    "topic": NOTICE,
                    "then": [{"keyword": "agent-notice"}],
                },
                {
                    "name": "Letter",
                    "senders": ["*@bank.example"],
                    "topic": OTHER,
                    "then": [{"keyword": "agent-letter"}],
                },
                {
                    "name": "Statement",
                    "senders": ["*@bank.example"],
                    "topic": "Statements of an account",
                    "then": [{"keyword": "agent-statement"}],
                },
            ],
        }
    ]
}


def _agent(
    tmp_path: Path, chain: dict[str, Any] | None = None, **values: Any
) -> Categorization:
    values.setdefault("embedding_model", "embedder")
    found = Categorization(
        settings(
            stage="full",
            categorization_file=written(tmp_path, chain or ALIKE_CHAIN),
            **values,
        )
    )
    found.prepare()
    return found


class Earlier:
    """Earlier decisions as the runtime offers them, from a script."""

    def __init__(
        self,
        *near: tuple[str, float],
        threshold: float = 0.85,
        neighbours: int = 2,
        check_percent: int = 0,
    ) -> None:
        self.near = [
            Neighbour(f"old{n}", value, similarity)
            for n, (value, similarity) in enumerate(near)
        ]
        self.terms = AlikeTerms(
            threshold=threshold, neighbours=neighbours, check_percent=check_percent
        )
        self.asked: list[str] = []

    async def neighbours(
        self, space: str, text: str, *, least: float, thread_id: str | None
    ) -> list[Neighbour]:
        self.asked.append(space)
        found = [n for n in self.near if n.similarity >= least]
        return sorted(found, key=lambda n: -n.similarity)


def _context(model: Scripted, earlier: Earlier) -> Context:
    return Context(
        model=model,
        reader=cast(Any, None),
        items=cast(Any, None),
        now=lambda: datetime(2026, 12, 5),
        alike=earlier,
    )


async def _decided(
    tmp_path: Path,
    earlier: Earlier,
    *answers: dict[str, str],
    sender: str = "billing@hosting.example",
    chain: dict[str, Any] | None = None,
) -> tuple[Decision, Scripted]:
    agent = _agent(tmp_path, chain or ALIKE_CHAIN)
    model = Scripted(*answers)
    found = message(sender)
    decision = await agent.decide(found, _context(model, earlier))
    if decision.source == "model":
        decision = check(decision, model.parts)
    return decision, model


INVOICE_ANSWER = {"group": "Invoice", "quote": QUOTE}


async def test_two_alike_decisions_settle_it_without_the_model(
    tmp_path: Path,
) -> None:
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))

    decision, model = await _decided(tmp_path, earlier)

    assert model.asked == []
    assert (decision.label, decision.source) == ("Invoice", "baseline")
    assert decision.details["match"] == "alike"
    assert (decision.details["neighbours"], decision.details["similarity"]) == (
        "2",
        "0.900",
    )
    assert decision.details["nearest"] == "old0"
    assert decision.evidence == ()


async def test_one_alike_decision_is_not_enough_at_two(tmp_path: Path) -> None:
    earlier = Earlier(("Invoice", 0.93))

    decision, model = await _decided(tmp_path, earlier, INVOICE_ANSWER)

    assert len(model.asked) == 1
    assert decision.details["match"] == "topic"


async def test_one_alike_decision_is_enough_at_one(tmp_path: Path) -> None:
    earlier = Earlier(("Notice", 0.93), neighbours=1)

    decision, model = await _decided(tmp_path, earlier)

    assert model.asked == []
    assert (decision.label, decision.details["match"]) == ("Notice", "alike")


async def test_below_the_threshold_the_model_decides_and_leaves_an_example(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path, ALIKE_CHAIN)
    earlier = Earlier(("Notice", 0.84), ("Notice", 0.8))

    decision, model = await _decided(tmp_path, earlier, INVOICE_ANSWER)

    assert len(model.asked) == 1
    assert (decision.label, decision.details["match"]) == ("Invoice", "topic")
    space = space_of(agent.chain.first)
    assert earlier.asked == [space]
    assert agent.exemplars.of(decision) == [Exemplar(space, "Invoice")]


async def test_none_of_the_model_is_an_example_too(tmp_path: Path) -> None:
    agent = _agent(tmp_path, ALIKE_CHAIN)

    decision, _ = await _decided(tmp_path, Earlier(), {"group": "none", "quote": ""})

    assert decision.label == "none"
    assert agent.exemplars.of(decision) == [
        Exemplar(space_of(agent.chain.first), "none")
    ]


@pytest.mark.parametrize("group", ["Letter", "none"])
async def test_a_choice_among_the_senders_categories_leaves_no_example(
    tmp_path: Path, group: str
) -> None:
    """The bank's mail is chosen among Letter and Statement alone: what
    the model chose there holds for no mail of another sender."""
    agent = _agent(tmp_path, ALIKE_CHAIN)

    decision, model = await _decided(
        tmp_path,
        Earlier(),
        {"group": group, "quote": QUOTE},
        sender="desk@bank.example",
    )

    assert len(model.asked) == 1
    assert (decision.label, decision.details["among"]) == (group, "senders")
    assert agent.exemplars.of(decision) == []


async def test_a_category_by_likeness_leaves_no_example(tmp_path: Path) -> None:
    agent = _agent(tmp_path, ALIKE_CHAIN)
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))

    decision, _ = await _decided(tmp_path, earlier)

    assert agent.exemplars.of(decision) == []


async def test_none_is_handed_on_as_a_category(tmp_path: Path) -> None:
    earlier = Earlier(("none", 0.95), ("none", 0.91))

    decision, model = await _decided(tmp_path, earlier)

    assert model.asked == []
    assert (decision.label, decision.details["match"]) == ("none", "alike")


async def test_alike_says_whether_a_rule_names_the_sender(tmp_path: Path) -> None:
    earlier = Earlier(("Letter", 0.93), ("Letter", 0.9))

    named, _ = await _decided(tmp_path, earlier, sender="desk@bank.example")
    unnamed, _ = await _decided(tmp_path, Earlier(("none", 0.95), ("none", 0.91)))

    assert (named.label, named.details["named"]) == ("Letter", "yes")
    assert (unnamed.label, unnamed.details["match"]) == ("none", "alike")
    assert "named" not in unnamed.details


async def test_neighbours_that_differ_leave_it_to_the_model(tmp_path: Path) -> None:
    earlier = Earlier(("Invoice", 0.93), ("Notice", 0.9))

    decision, model = await _decided(tmp_path, earlier, INVOICE_ANSWER)

    assert len(model.asked) == 1
    assert decision.details["match"] == "topic"


async def test_a_category_the_model_could_not_choose_goes_to_the_model(
    tmp_path: Path,
) -> None:
    # The bank's mail is among Letter and Statement alone.
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))

    decision, model = await _decided(
        tmp_path,
        earlier,
        {"group": "Letter", "quote": QUOTE},
        sender="desk@bank.example",
    )

    assert len(model.asked) == 1
    assert (decision.label, decision.details["match"]) == ("Letter", "topic")


async def test_where_topic_would_not_ask_nothing_is_embedded(tmp_path: Path) -> None:
    """A sender of the bank among a group with no topic as well: no
    group, as topic would not ask, and no neighbours asked for."""
    chain = copy.deepcopy(ALIKE_CHAIN)
    chain["dimensions"][0]["categories"].append(
        {
            "name": "Plain",
            "senders": ["d*@bank.example"],
            "then": [{"keyword": "agent-plain"}],
        }
    )
    earlier = Earlier(("none", 0.95), ("none", 0.91))

    decision, model = await _decided(
        tmp_path, earlier, sender="desk@bank.example", chain=chain
    )

    assert earlier.asked == []
    assert model.asked == []
    assert decision.details["match"] == "ambiguous"


async def test_the_control_share_asks_the_model_and_records_both(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path, ALIKE_CHAIN)
    earlier = Earlier(("Notice", 0.93), ("Notice", 0.9), check_percent=100)

    decision, model = await _decided(tmp_path, earlier, INVOICE_ANSWER)

    assert len(model.asked) == 1
    assert (decision.label, decision.details["match"]) == ("Invoice", "topic")
    assert decision.details["alike"] == "Notice"
    assert agent.exemplars.of(decision) == [
        Exemplar(space_of(agent.chain.first), "Invoice")
    ]


def test_the_control_share_is_chosen_by_the_id_of_the_mail() -> None:
    chosen = [checked(f"m{n}", 30) for n in range(1000)]

    assert chosen == [checked(f"m{n}", 30) for n in range(1000)]
    assert 250 < sum(chosen) < 350
    assert not any(checked(f"m{n}", 0) for n in range(100))
    assert all(checked(f"m{n}", 100) for n in range(100))


async def test_a_refresh_keeps_a_category_likeness_found(tmp_path: Path) -> None:
    agent = _agent(tmp_path, ALIKE_CHAIN)
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))
    decision, _ = await _decided(tmp_path, earlier)

    again = agent.refresh(decision, message("billing@hosting.example"))

    assert (again.label, again.details["match"]) == ("Invoice", "alike")
    assert again.source == "baseline"


async def test_a_held_category_found_by_likeness_holds_its_keyword(
    tmp_path: Path,
) -> None:
    chain = copy.deepcopy(ALIKE_CHAIN)
    chain["dimensions"][0]["categories"][0]["hold"] = True
    agent = _agent(tmp_path, chain)
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))
    decision, _ = await _decided(tmp_path, earlier, chain=chain)
    found = message("billing@hosting.example")

    requests = await agent.effect(decision, found, _context(Scripted(), earlier))

    assert decision.details["hold"] == "yes"
    assert plain(requests) == [("add_keyword", "agent-invoice", True)]


async def test_a_required_sender_check_holds_a_category_found_by_likeness(
    tmp_path: Path,
) -> None:
    chain = copy.deepcopy(ALIKE_CHAIN)
    chain["dimensions"][0]["categories"][0]["sender_check"] = "required"
    agent = _agent(tmp_path, chain)
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))
    decision, _ = await _decided(tmp_path, earlier, chain=chain)
    found = message("billing@hosting.example")

    requests = await agent.effect(decision, found, _context(Scripted(), earlier))

    assert Placed.of(found).sender_check != "pass"
    assert plain(requests) == [("add_keyword", "agent-invoice", True)]


def test_the_report_counts_what_earlier_decisions_found(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    found = Decision(label="Invoice", source="baseline", details={"match": "alike"})
    agreed = Decision(
        label="Invoice", source="model", details={"match": "topic", "alike": "Invoice"}
    )
    differed = Decision(
        label="Notice", source="model", details={"match": "topic", "alike": "Invoice"}
    )

    lines = agent.summarize(
        [
            Shown("a@one.example", found),
            Shown("b@one.example", agreed),
            Shown("c@one.example", differed),
        ]
    )

    assert (
        "kind by earlier decisions alike: 1 found, 1 of 2 checked decided alike "
        "by the model"
    ) in lines


async def test_a_span_names_the_match_alike_never_the_category(
    tmp_path: Path,
) -> None:
    agent = _agent(tmp_path)
    decision, _ = await _decided(tmp_path, Earlier(("Notice", 0.93), ("Notice", 0.9)))

    [part] = agent.trace_parts(decision)

    assert dict(part.attributes) == {
        "dimension": "kind",
        "recognizer": "alike",
        "source": "code",
        "category": "label-2",
    }


def test_a_list_without_alike_keeps_its_version() -> None:
    assert read_chain(CHAIN).version == "list-cdee83e2d1fd"


def test_switching_alike_on_is_new_work() -> None:
    chain = copy.deepcopy(CHAIN)
    chain["dimensions"][1]["alike"] = True

    version = read_chain(chain).version

    assert version != read_chain(CHAIN).version
    assert version.endswith("-alike-1")


async def test_a_list_without_alike_asks_for_no_neighbours(tmp_path: Path) -> None:
    agent = _agent(tmp_path, CHAIN)
    earlier = Earlier(("Invoice", 0.93), ("Invoice", 0.9))

    decision = await decided(
        agent, message("billing@hosting.example"), Scripted(INVOICE_ANSWER)
    )
    with_earlier = await agent.decide(
        message("billing@hosting.example"),
        _context(Scripted(INVOICE_ANSWER), earlier),
    )

    assert earlier.asked == []
    assert with_earlier.details == decision.details
    assert agent.exemplars.of(decision) == []
    assert agent.limits.embeddings_per_day > 0


@pytest.mark.parametrize("value", [False, "yes", 1])
def test_alike_is_true_or_left_out(tmp_path: Path, value: object) -> None:
    chain = copy.deepcopy(ALIKE_CHAIN)
    chain["dimensions"][0]["alike"] = value

    with pytest.raises(ConfigError, match="alike"):
        _agent(tmp_path, chain)


def test_alike_needs_a_category_with_a_topic(tmp_path: Path) -> None:
    chain = copy.deepcopy(CHAIN)
    chain["dimensions"][0]["alike"] = True

    with pytest.raises(ConfigError) as raised:
        _agent(tmp_path, chain)

    said = str(raised.value)
    assert "partner" in said
    assert "Bank" not in said
    assert "bank.example" not in said


def test_alike_needs_an_embedding_model(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="EMBEDDING_MODEL"):
        _agent(tmp_path, ALIKE_CHAIN, embedding_model=None)


def test_the_examples_name_their_spaces_and_text(tmp_path: Path) -> None:
    agent = _agent(tmp_path)
    space = space_of(agent.chain.first)
    found = message("billing@hosting.example")

    assert agent.exemplars.spaces() == {space}
    assert agent.exemplars.text(found, space) == render(found)
    assert agent.exemplars.text(found, "other-space") is None
    assert _agent(tmp_path, CHAIN).exemplars.spaces() == frozenset()
