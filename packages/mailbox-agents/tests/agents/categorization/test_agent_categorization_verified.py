"""A category that asks for a passed sender check: what follows from it
is recorded only for a mail whose check did not pass, and a list without
the field keeps its version."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.categorization.agent import Categorization
from benethos_mailbox_agents.agents.categorization.lists import read_chain
from benethos_mailbox_agents.agents.categorization.plan import Found, requests_for
from benethos_mailbox_agents.contract import Placed
from benethos_mailbox_agents.records import MessageRef

from ...agents_helpers import settings

BANK = {"name": "Bank", "keyword": "agent-bank", "senders": ["*@bank.example"]}
CHAIN = {
    "dimensions": [
        {
            "name": "partner",
            "categories": [
                {
                    "name": "Bank",
                    "senders": ["*@bank.example"],
                    "then": [{"keyword": "agent-bank"}],
                }
            ],
        }
    ]
}


def _chain(check: str | None) -> dict[str, Any]:
    category = dict(CHAIN["dimensions"][0]["categories"][0])
    if check is not None:
        category["sender_check"] = check
    return {"dimensions": [{"name": "partner", "categories": [category]}]}


def _groups(check: str | None) -> dict[str, Any]:
    group: dict[str, Any] = dict(BANK)
    if check is not None:
        group["sender_check"] = check
    return {"groups": [group]}


@pytest.mark.parametrize("listed", [_groups, _chain])
def test_a_list_without_the_check_keeps_its_version(listed: Any) -> None:
    without = read_chain(listed(None)).version

    assert read_chain(listed("off")).version == without
    assert read_chain(listed("required")).version != without


def test_the_check_takes_required_or_off_alone() -> None:
    with pytest.raises(ValueError, match="sender_check"):
        read_chain(_groups("strict"))


@pytest.mark.parametrize(
    ("check", "held", "why"),
    [
        ("pass", False, None),
        ("unknown", True, "sender_check"),
        ("fail", True, "sender_check"),
    ],
)
def test_a_category_that_asks_for_the_check_holds_without_a_pass(
    check: str, held: bool, why: str | None
) -> None:
    chain = read_chain(_groups("required")).chain
    dimension = chain.first
    found = [Found(dimension.categories[0])]
    placed = Placed(
        ref=MessageRef(account_id="acc1", message_id="m1"),
        folders=(),
        keywords=(),
        sender_check=check,  # type: ignore[arg-type]
    )

    asked = requests_for(found, placed, "agent-categorized")

    assert [(r.keyword, r.held, r.held_for) for r in asked] == [
        ("agent-bank", held, why)
    ]


def test_without_the_field_a_mail_of_no_check_is_marked() -> None:
    chain = read_chain(_groups(None)).chain
    dimension = chain.first
    found = [Found(dimension.categories[0])]
    placed = Placed(
        ref=MessageRef(account_id="acc1", message_id="m1"),
        folders=(),
        keywords=(),
    )

    assert [r.held for r in requests_for(found, placed, "agent-categorized")] == [False]


def test_the_agent_says_whether_it_waits_for_the_check(tmp_path: Path) -> None:
    found = {}
    for check in (None, "required"):
        path = tmp_path / f"{check}.json"
        path.write_text(json.dumps(_groups(check)), encoding="utf-8")
        agent = Categorization(settings(categorization_file=str(path)))
        found[check] = agent.checks_senders()

    assert found == {None: False, "required": True}
