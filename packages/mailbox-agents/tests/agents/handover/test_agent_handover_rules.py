"""The list of handover: what it refuses, and which rule holds."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.handover.rules import Rules
from benethos_mailbox_agents.contract import load_list
from benethos_mailbox_agents.errors import ConfigError


def load_rules(path: Path) -> Rules:
    return load_list(path, Rules, "handover")


BOOKS = {"keywords": ["agent-invoice"], "to": "bookkeeper", "results": ["summarizing"]}


def _write(tmp_path: Path, data: Any) -> Path:
    path = tmp_path / "handover.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# Every text of the owner the lists below hold: none may stand in a message.
OWN_TEXT = ("secret", "Secret", "agent-secret")


@pytest.mark.parametrize(
    ("data", "says"),
    [
        ({"rules": []}, "rules: Tuple should have at least 1 item"),
        ({"rules": [{"keywords": ["agent-secret"]}]}, "rules.0.to: Field required"),
        ({"rules": [{"keywords": ["agent-secret"], "to": "../secret"}]}, "rules.0.to"),
        ({"rules": [{"keywords": ["agent-secret"], "to": "a secret"}]}, "rules.0.to"),
        ({"rules": [{"keywords": ["agent-secret"], "to": "x" * 129}]}, "rules.0.to"),
        (
            {
                "rules": [
                    {"keywords": ["agent-secret"], "to": "a", "results": ["Secret"]}
                ]
            },
            "rules.0.results",
        ),
        (
            {
                "rules": [
                    {"keywords": ["agent-secret"], "to": "a", "results": ["secret/"]}
                ]
            },
            "rules.0.results",
        ),
        ({"rules": [{"keywords": ["Agent-Secret"], "to": "a"}]}, "rules.0.keywords"),
        (
            {"rules": [{"keywords": ["agent-secret"], "to": "a", "send": True}]},
            "rules.0.send",
        ),
        (
            {
                "rules": [
                    {"keywords": ["agent-secret"], "to": "a", "sender_check": "secret"}
                ]
            },
            "rules.0.sender_check",
        ),
        (
            {
                "rules": [
                    {"keywords": ["agent-secret"], "to": "a", "include": ["secret"]}
                ]
            },
            "rules.0.include",
        ),
        ({"on": {"keywords": ["secret*x"]}, "rules": [BOOKS]}, "on.keywords"),
    ],
)
def test_a_wrong_list_is_refused_by_place(tmp_path: Path, data: Any, says: str) -> None:
    with pytest.raises(ConfigError) as refused:
        load_rules(_write(tmp_path, data))

    assert says in refused.value.message
    assert not any(text in refused.value.message for text in OWN_TEXT)


def test_a_file_that_is_no_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "handover.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(ConfigError, match="is no JSON"):
        load_rules(path)


def test_the_first_rule_that_fits_holds() -> None:
    rules = Rules.model_validate(
        {
            "rules": [
                {"keywords": ["agent-invoice", "agent-urgent"], "to": "desk"},
                BOOKS,
                {"keywords": ["agent-invoice"], "to": "archive"},
            ]
        }
    )

    assert rules.first(("Agent-Invoice",)) == (2, rules.rules[1])
    assert rules.first(("agent-invoice", "agent-urgent"))[0] == 1  # type: ignore[index]
    assert rules.first(("agent-other",)) is None


def test_what_the_list_waits_for() -> None:
    rules = Rules.model_validate(
        {
            "rules": [
                BOOKS,
                {
                    "keywords": ["agent-summarized"],
                    "to": "bookkeeper",
                    "results": ["categorization/bookkeeping", "summarizing"],
                },
                {"keywords": ["agent-summarized"], "to": "archive"},
            ]
        }
    )

    assert rules.waiting() == ("agent-invoice", "agent-summarized")
    assert rules.rules[0].sender_check == "required"


def test_on_names_what_the_list_waits_for() -> None:
    rules = Rules.model_validate({"on": {"keywords": ["agent-*"]}, "rules": [BOOKS]})

    assert rules.waiting() == ("agent-*",)
    assert rules.waits_for("Agent-Summarized")


def test_what_of_the_mail_goes_along_is_named_once_and_nothing_by_default(
    tmp_path: Path,
) -> None:
    both = {**BOOKS, "include": ["attachments", "text", "attachments"]}

    found = load_rules(_write(tmp_path, {"rules": [BOOKS, both]}))

    assert found.rules[0].include == ()
    assert found.rules[1].include == ("attachments", "text")
