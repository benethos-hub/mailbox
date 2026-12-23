"""The scoring per label and per field, the rules beside the model."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from benethos_mailbox_agents.agents.counting.agent import Counting
from benethos_mailbox_agents.evaluation.gold import GoldItem
from benethos_mailbox_agents.evaluation.report import build
from benethos_mailbox_agents.evaluation.scoring import (
    FieldScore,
    LabelScore,
    Outcome,
    same_label,
    score,
)
from benethos_mailbox_agents.records import LABEL, Decision, Evidence

from ..agents_helpers import settings

WHEN = datetime(2026, 12, 23, tzinfo=UTC)


def gold(label: str, **fields: str | None) -> GoldItem:
    return GoldItem(account_id="a", message_id=label, label=label, fields=fields)


def decided(label: str, source: str = "model", **fields: str) -> Decision:
    return Decision(label=label, source=source, fields=fields)


def test_same_ignores_case_and_whitespace() -> None:
    assert same_label("Cloud  Host", "cloud host")
    assert not same_label("CloudHost", "Telco")
    assert same_label(None, "  ")


def test_precision_and_recall_per_label() -> None:
    outcomes = [
        Outcome(gold("invoice"), None, decided("invoice")),
        Outcome(gold("invoice"), None, decided("other")),
        Outcome(gold("other"), None, decided("invoice")),
        Outcome(gold("other"), None, decided("other")),
        Outcome(gold("other"), None, decided("other")),
    ]

    model, _ = score(outcomes)

    invoice = model.labels["invoice"]
    assert (invoice.true_positive, invoice.false_positive, invoice.false_negative) == (
        1,
        1,
        1,
    )
    assert invoice.precision == 0.5
    assert invoice.recall == 0.5
    assert model.labels["other"].precision == pytest.approx(2 / 3)
    assert model.accuracy == pytest.approx(3 / 5)


def test_a_label_in_another_case_is_one_label() -> None:
    """Counted as the gold set spells it, also where the first answer that
    names it stands beside another gold label."""
    outcomes = [
        Outcome(gold("other"), decided("HOSTING", "baseline"), decided("Hosting")),
        Outcome(gold("hosting"), None, decided("Hosting")),
        Outcome(gold("Web  hosting"), None, decided("web hosting")),
    ]

    model, rules = score(outcomes)

    assert set(model.labels) == {"other", "hosting", "Web  hosting"}
    assert set(rules.labels) == set(model.labels)
    assert model.agreed == 2
    hosting = model.labels["hosting"]
    assert (hosting.true_positive, hosting.false_positive, hosting.false_negative) == (
        1,
        1,
        0,
    )


def test_a_declared_label_has_one_name_in_the_report() -> None:
    """The one the agent declares, however the gold set spells it. A label
    it does not declare is numbered."""
    rules = "baseline"
    outcomes = [
        Outcome(
            gold(" Counted "), decided("counted", rules), decided("counted", rules)
        ),
        Outcome(gold("counted"), decided("COUNTED", rules), decided("Private", rules)),
    ]

    report = build(Counting(settings()), "alias", outcomes, WHEN)

    assert set(report["model"]["labels"]) == {"counted", "label-1"}
    assert set(report["baseline"]["labels"]) == {"counted"}
    assert report["model"]["labels"]["counted"]["true_positive"] == 1
    assert report["baseline"]["labels"]["counted"]["true_positive"] == 2


def test_no_answer_and_a_refusal_count_as_unanswered() -> None:
    refused = decided("invoice").model_copy(update={"refused": "evidence"})
    outcomes = [
        Outcome(gold("invoice"), None, None, failure="answer_refused"),
        Outcome(gold("invoice"), None, refused),
    ]

    model, _ = score(outcomes)

    assert (model.unanswered, model.refused, model.agreed) == (2, 1, 0)
    assert model.labels["invoice"].false_negative == 2
    assert model.labels["invoice"].precision is None


def test_each_field_right_wrong_missing_invented_or_empty() -> None:
    field = FieldScore("supplier")
    for expected, found in [
        ("CloudHost", "cloudhost"),
        ("CloudHost", "Telco"),
        ("CloudHost", None),
        (None, "Telco"),
        (None, None),
    ]:
        field.count(expected, found)

    assert (field.right, field.wrong, field.missing, field.invented, field.empty) == (
        1,
        1,
        1,
        1,
        1,
    )


def test_the_rules_are_scored_beside_the_model() -> None:
    outcomes = [
        Outcome(gold("invoice"), decided("other", "baseline"), decided("invoice")),
        Outcome(gold("other"), decided("other", "baseline"), decided("other")),
    ]

    model, rules = score(outcomes)

    assert (model.agreed, rules.agreed) == (2, 1)
    assert rules.labels["invoice"].recall == 0.0


def test_an_empty_score_has_no_ratios() -> None:
    assert LabelScore("x").precision is None
    assert LabelScore("x").recall is None
    model, _ = score([])
    assert model.accuracy is None


def test_what_the_evidence_check_did_to_each_field_is_counted() -> None:
    """Also for a field no gold line names, such as a free text."""
    checked = Decision(
        label="asks",
        source="model",
        fields={"deadline": "15.01.2027"},
        evidence=(
            Evidence(field=LABEL, value="asks", quote="q", found=True),
            Evidence(field="gist", value="g", quote="not there", found=False),
            Evidence(field="deadline", value="15.01.2027", quote="bis", found=True),
        ),
    )
    by_rules = Decision(
        label="asks",
        source="baseline",
        evidence=(Evidence(field="sender", value="x", quote="x"),),
    )
    outcomes = [
        Outcome(gold("asks"), by_rules, checked),
        Outcome(gold("asks"), None, checked),
    ]

    model, rules = score(outcomes)

    assert dict(model.kept) == {"deadline": 2}
    assert dict(model.dropped) == {"gist": 2}
    assert not rules.kept and not rules.dropped
