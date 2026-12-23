"""The table of commands in the service's README names every command."""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterator

from benethos_mailbox_service.cli import parser

from .source_helpers import REPOSITORY

README = REPOSITORY / "packages" / "mailbox-service" / "README.md"

# Options every command takes, named once in the README, not per row.
EVERYWHERE = {"--env-file", "--version", "--help"}


def commands(
    found: argparse.ArgumentParser, path: tuple[str, ...] = ()
) -> Iterator[tuple[str, argparse.ArgumentParser]]:
    """Every command of ``found`` that runs something, by its words."""
    nested = [
        action
        for action in found._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    if not nested:
        yield " ".join(path), found
    for action in nested:
        for name, child in action.choices.items():
            yield from commands(child, (*path, name))


def options(found: argparse.ArgumentParser) -> set[str]:
    return {
        text
        for action in found._actions
        for text in action.option_strings
        if text.startswith("--")
    }


def missing(text: str) -> list[str]:
    """What the section Commands of ``text`` does not name: a command in
    the first column of its table, an option of a command anywhere in
    the section."""
    section = text.split("\n## Commands\n", 1)[1].split("\n## ", 1)[0]
    first = [
        line.split("|")[1] for line in section.splitlines() if line.startswith("| `")
    ]
    found = []
    for name, command in commands(parser()):
        if not any(re.search(rf"`{re.escape(name)}(?![\w-])", cell) for cell in first):
            found.append(name)
        found += [
            f"{name} {option}"
            for option in sorted(options(command) - EVERYWHERE)
            if option not in section
        ]
    return found


def test_the_readme_names_every_command_and_option() -> None:
    text = README.read_text(encoding="utf-8")
    assert missing(text) == []
    for option in sorted(options(parser()) - {"--help"}):
        assert option in text


def test_a_command_or_an_option_left_out_is_seen() -> None:
    text = README.read_text(encoding="utf-8")
    without = "\n".join(
        line for line in text.splitlines() if not line.startswith("| `settings app")
    )
    assert "settings app" in missing(without)
    assert "settings app --remove" in missing(text.replace("`--remove`", ""))
