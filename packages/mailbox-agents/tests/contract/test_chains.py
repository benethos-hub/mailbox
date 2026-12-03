"""Agents read together: a circle among them, and a keyword one waits
for that none of them sets, from what every agent answers alone."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.filing.agent import Filing
from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.contract import (
    Agent,
    ChainFound,
    chain_problems,
    circles,
)
from benethos_mailbox_agents.contract.chains import unset

from ..agents_helpers import settings


def _waiting(*patterns: str) -> object:
    return lambda keyword: keyword in patterns


def test_a_circle_is_found_once_from_the_first() -> None:
    sets = {"a": {"x"}, "b": {"y"}, "c": {"z"}}
    waits = {"a": _waiting("y"), "b": _waiting("x"), "c": _waiting("x")}

    assert circles(sets, waits) == [["a", "b", "a"]]  # type: ignore[arg-type]


def test_one_that_waits_for_what_it_sets_is_a_circle_alone() -> None:
    assert circles({"a": {"x"}}, {"a": _waiting("x")}) == [["a", "a"]]  # type: ignore[dict-item]


def test_a_pattern_is_set_when_a_keyword_it_starts_is() -> None:
    sets = {"partner": {"agent-partner-telco"}}
    waiting = {"bookkeeping": ("agent-partner-*",), "filing": ("agent-invoice",)}

    assert unset(sets, waiting) == [("filing", "agent-invoice")]


def _filing(tmp_path: Path, name: str, *keywords: str) -> Filing:
    listed = tmp_path / f"{name}.json"
    rules = [{"keywords": list(keywords), "move": "Done"}]
    listed.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    found = Filing(settings(filing_file=listed, instance=name))
    found.prepare()
    return found


def _summarizing(*keywords: str) -> Summarizing:
    found = Summarizing(settings(summarizing_keywords=list(keywords)))
    found.prepare()
    return found


def _categorization(tmp_path: Path) -> Categorization:
    listed = tmp_path / "partner.json"
    listed.write_text(
        json.dumps(
            {
                "mark_done": True,
                "dimensions": [
                    {
                        "name": "partner",
                        "categories": [
                            {
                                "name": "Telco",
                                "senders": ["*@telco.example"],
                                "then": [{"keyword": "agent-partner-telco"}],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    found = Categorization(settings(categorization_file=listed, instance="partner"))
    found.prepare()
    return found


def _by_label(*agents: Agent) -> dict[str, Agent]:
    return {agent.label: agent for agent in agents}


def test_different_agents_close_a_circle(tmp_path: Path) -> None:
    filing = _filing(tmp_path, "done", "agent-summarized")
    summarizing = _summarizing("agent-filed-done")

    found = chain_problems(_by_label(filing, summarizing))

    assert found.circles == ("a circle: filing/done -> summarizing -> filing/done",)
    assert found.notes == ()


def test_a_chain_without_a_circle_notes_what_none_sets(tmp_path: Path) -> None:
    partner = _categorization(tmp_path)
    summarizing = _summarizing("agent-categorized-partner")
    filing = _filing(tmp_path, "invoices", "agent-invoice")

    found = chain_problems(_by_label(partner, summarizing, filing))

    assert found.circles == ()
    assert found.notes == (
        "filing/invoices waits for agent-invoice, which none of the agents named sets",
    )


@pytest.mark.parametrize("keywords", [(), ("agent-partner-*",)])
def test_an_agent_that_waits_for_nothing_or_is_served_has_no_note(
    tmp_path: Path, keywords: tuple[str, ...]
) -> None:
    found = chain_problems(
        _by_label(_categorization(tmp_path), _summarizing(*keywords))
    )

    assert found == ChainFound(circles=(), notes=())
