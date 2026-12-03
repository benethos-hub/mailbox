"""``check`` without ``--agent``: several agents, each with the settings
file it runs with, read together."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benethos_mailbox_agents.cli import main


def _filing(tmp_path: Path, waits_for: str) -> Path:
    listed = tmp_path / "filing.json"
    rules = [{"keywords": [waits_for], "move": "Done"}]
    listed.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    found = tmp_path / "filing.env"
    found.write_text(f"MAILBOX_AGENTS_FILING_FILE={listed}\n", encoding="utf-8")
    return found


def _summarizing(tmp_path: Path, waits_for: str) -> Path:
    found = tmp_path / "summarizing.env"
    found.write_text(
        f"MAILBOX_AGENTS_SUMMARIZING_KEYWORDS={waits_for}\n", encoding="utf-8"
    )
    return found


def test_a_circle_across_agents_fails_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filing = _filing(tmp_path, "agent-summarized")
    summarizing = _summarizing(tmp_path, "agent-filed-done")

    code = main(["check", f"filing/done={filing}", f"summarizing={summarizing}"])

    assert code == 1
    out = capsys.readouterr().out
    assert "a circle: filing/done -> summarizing -> filing/done" in out


def test_a_chain_without_a_circle_passes_with_a_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filing = _filing(tmp_path, "agent-summarized")
    summarizing = _summarizing(tmp_path, "agent-invoice")

    code = main(["check", f"filing={filing}", f"summarizing={summarizing}"])

    assert code == 0
    out = capsys.readouterr().out
    assert "note: summarizing waits for agent-invoice, which none" in out
    assert "2 agents, no circle found" in out


@pytest.mark.parametrize("item", ["summarizing", "=x.env", "summarizing="])
def test_an_item_without_its_file_is_refused(
    item: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", item]) == 2

    assert "is not agent=file or agent/instance=file" in capsys.readouterr().err


def test_an_agent_named_twice_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summarizing = _summarizing(tmp_path, "agent-invoice")

    code = main(["check", f"summarizing={summarizing}", f"summarizing={summarizing}"])

    assert code == 2
    assert "summarizing is named twice" in capsys.readouterr().err


def _handover(tmp_path: Path, keywords: list[str]) -> Path:
    listed = tmp_path / "handover.json"
    rules = [{"keywords": keywords, "to": "bookkeeper", "results": ["summarizing"]}]
    listed.write_text(json.dumps({"rules": rules}), encoding="utf-8")
    found = tmp_path / "handover.env"
    found.write_text(f"MAILBOX_AGENTS_HANDOVER_FILE={listed}\n", encoding="utf-8")
    return found


@pytest.mark.parametrize(
    ("keywords", "early"),
    [(["agent-invoice"], True), (["agent-invoice", "agent-summarized"], False)],
)
def test_a_result_sent_before_its_sign_is_a_note(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    keywords: list[str],
    early: bool,
) -> None:
    handover = _handover(tmp_path, keywords)
    summarizing = _summarizing(tmp_path, "agent-invoice")

    code = main(["check", f"handover={handover}", f"summarizing={summarizing}"])

    assert code == 0
    said = "note: handover sends the result of summarizing without waiting"
    assert (said in capsys.readouterr().out) is early
