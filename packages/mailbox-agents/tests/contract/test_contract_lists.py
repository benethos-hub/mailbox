"""The list an actor reads, as the contract shares it: what it waits for,
which rule fits first, whether a rule waits for a passed sender check,
how the loader refuses a list, and when the sender check holds a rule
back."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import Field

from benethos_mailbox_agents.contract import (
    CheckedRule,
    ListRule,
    Placed,
    RuleList,
    load_list,
)
from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.records import MessageRef


class Plain(RuleList[ListRule]):
    rules: tuple[ListRule, ...] = Field(min_length=1, max_length=3)


class Checked(RuleList[CheckedRule]):
    rules: tuple[CheckedRule, ...] = Field(min_length=1, max_length=3)


def _load(tmp_path: Path, data: Any, model: type[Any] = Plain) -> Any:
    path = tmp_path / "list.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return load_list(path, model, "sample")


def test_it_waits_for_on_or_else_for_the_keywords_of_its_rules(
    tmp_path: Path,
) -> None:
    rules = [{"keywords": ["agent-a", "agent-b"]}, {"keywords": ["agent-a"]}]

    found = _load(tmp_path, {"rules": rules})
    assert found.waiting() == ("agent-a", "agent-b")
    assert found.waits_for("AGENT-B")

    found = _load(tmp_path, {"on": {"keywords": ["agent-*"]}, "rules": rules})
    assert found.waiting() == ("agent-*",)
    assert found.waits_for("agent-c")


def test_the_first_rule_that_fits_holds(tmp_path: Path) -> None:
    rules = [{"keywords": ["agent-a", "agent-b"]}, {"keywords": ["agent-a"]}]
    found = _load(tmp_path, {"rules": rules})

    assert found.first(("Agent-A",)) == (2, found.rules[1])
    assert found.first(("agent-b", "agent-a")) == (1, found.rules[0])
    assert found.first(("agent-c",)) is None


@pytest.mark.parametrize(
    ("data", "said"),
    [
        ({"rules": [{"keywords": ["Agent A"]}]}, "rules.0.keywords"),
        ({"on": {"keywords": ["a*b"]}, "rules": [{"keywords": ["a"]}]}, "on"),
        ({"rules": [{"keywords": ["a"], "other": 1}]}, "rules.0.other"),
        ({"rules": [{"keywords": ["a"]}] * 4}, "rules"),
    ],
)
def test_a_wrong_list_names_the_place_and_not_the_text(
    tmp_path: Path, data: dict[str, Any], said: str
) -> None:
    with pytest.raises(ConfigError) as raised:
        _load(tmp_path, data)

    assert str(raised.value).startswith(f"the sample list list.json: {said}")
    assert "Agent A" not in str(raised.value)


def test_a_list_that_is_no_json_or_cannot_be_read(tmp_path: Path) -> None:
    path = tmp_path / "list.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="the sample list list.json is no JSON"):
        load_list(path, Plain, "sample")

    with pytest.raises(ConfigError, match=r"cannot be read \(FileNotFoundError\)"):
        load_list(tmp_path / "missing.json", Plain, "sample")


@pytest.mark.parametrize(
    ("rules", "checks"),
    [
        ([{"keywords": ["a"]}], True),
        ([{"keywords": ["a"], "sender_check": "off"}], False),
        ([{"keywords": ["a"], "sender_check": "off"}, {"keywords": ["b"]}], True),
    ],
)
def test_a_list_checks_senders_where_a_rule_waits_for_a_pass(
    tmp_path: Path, rules: list[dict[str, Any]], checks: bool
) -> None:
    assert _load(tmp_path, {"rules": rules}, Checked).checks_senders() is checks
    plain = [{"keywords": rule["keywords"]} for rule in rules]
    assert not _load(tmp_path, {"rules": plain}).checks_senders()


@pytest.mark.parametrize(
    ("check", "asked", "held"),
    [
        ("pass", "required", False),
        ("unknown", "required", True),
        ("fail", "required", True),
        ("pass", "off", False),
        ("unknown", "off", False),
        ("fail", "off", True),
    ],
)
def test_the_sender_check_holds_a_rule_back(
    check: Literal["pass", "fail", "unknown"],
    asked: Literal["required", "off"],
    held: bool,
) -> None:
    placed = Placed(
        ref=MessageRef(account_id="acc", message_id="m1"),
        folders=(),
        keywords=(),
        sender_check=check,
    )

    assert placed.held(asked) is held
