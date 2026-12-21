"""The settings templates of config/benethos-mailbox-mcp/, one per
program: each names every setting of its program and no other."""

from __future__ import annotations

import re

import pytest

from benethos_mailbox_mcp.cli import options
from benethos_mailbox_mcp.settings import variable

from ..repository_helpers import ROOT

FOLDER = ROOT / "config" / "benethos-mailbox-mcp"

# A setting of a template, set or left as a comment.
SETTING = re.compile(r"^(?:# )?(MAILBOX_[A-Z_]+)=", re.MULTILINE)


def _named(program: str) -> set[str]:
    text = (FOLDER / f"{program}.env.example").read_text(encoding="utf-8")
    return set(SETTING.findall(text))


@pytest.mark.parametrize("program", sorted(options.PROGRAMS))
def test_a_template_names_every_setting_of_its_program_and_no_other(
    program: str,
) -> None:
    fields = options.PROGRAMS[program].settings.model_fields
    assert _named(program) == {variable(field) for field in fields}


def test_the_one_template_of_before_is_gone() -> None:
    """A template per program, none for all three."""
    assert not (FOLDER / ".env.example").exists()
