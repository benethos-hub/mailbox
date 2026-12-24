"""What never belongs in a versioned file, checked over every tracked file.

The pre-commit hook in .githooks/ looks at staged lines, and only where it
is enabled. This test reads the files git tracks, on every run of the
suite and so in CI, and fails on:

- a path of a machine or of a user, also in the form Git Bash and WSL
  write it,
- an id as the service gives it to a real account, user or token,
- a credential in the forms the pre-commit hook knows: a token by its
  prefix, and a value given to a name such as ``*_TOKEN`` or ``password``,
- an address or a sender pattern on a domain that is not reserved for
  examples (RFC 2606, RFC 6761), as a person's or a supplier's would be.

A line that must show such a form ends with ``pragma: allowlist secret``,
as for the hook. See CLAUDE.md, golden rules 5 and 8.

A second test fails on a character nobody sees, such as a mark of
direction or a zero-width space. A source writes it as its escape, and a
line that must hold it ends with ``pragma: allowlist unseen``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from .content_helpers import (
    ADDRESSES,
    ALLOW,
    ALLOW_UNSEEN,
    CREDENTIALS,
    EXAMPLE_ADDRESSES,
    IDS,
    NOTICES,
    PATHS,
    PROJECT_PATHS,
    REFERENCES,
    SHORT_IDS,
    UNSEEN_KEPT,
    credentials,
    problems,
    unseen,
)
from .repository_helpers import ROOT, repository_files, text_of, tracked


def test_the_repository_holds_none_of_it() -> None:
    files = tracked()
    assert len(files) > 500, "git listed too few files to be this repository"
    hits = []
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        for number, line in enumerate(text_of(path).splitlines(), 1):
            hits += [
                f"{name}:{number}: {problem}"
                for problem in problems(line)
                # A licence notice of a third party names its authors.
                if not (name in NOTICES and problem.startswith("address "))
            ]
    assert hits == [], "\n".join(hits)


def unseen_in(path: Path) -> list[str]:
    """Where ``path`` holds a character nobody sees: the line and the code
    point. Split at the line feed alone, since ``splitlines`` would take
    the separators of lines and paragraphs for breaks."""
    return [
        f"{number}: {code}"
        for number, line in enumerate(text_of(path).split("\n"), 1)
        for code in unseen(line)
    ]


def test_the_repository_holds_no_character_nobody_sees() -> None:
    hits = [
        f"{path.relative_to(ROOT).as_posix()}:{hit}"
        for path in tracked()
        if path.relative_to(ROOT).as_posix() not in UNSEEN_KEPT
        for hit in unseen_in(path)
    ]
    assert hits == [], "\n".join(hits)


def test_a_character_nobody_sees_is_found_unless_its_line_allows_it(
    tmp_path: Path,
) -> None:
    source = tmp_path / "turned.py"
    line = 'name = "abc\u202edef"'
    source.write_text(f"first\n{line}\n", encoding="utf-8")
    assert unseen_in(source) == ["2: U+202E"]
    source.write_text(f"first\n{line}  # {ALLOW_UNSEEN}\n", encoding="utf-8")
    assert unseen_in(source) == []
    source.write_text("\ufeffstart\n", encoding="utf-8")
    assert unseen_in(source) == ["1: U+FEFF"]


# -- the rules themselves, on lines put together so the scan above does
# -- not find them in this file.


@pytest.mark.parametrize("line", PATHS)
def test_a_path_of_a_machine_is_found(line: str) -> None:
    assert problems(line)


@pytest.mark.parametrize("line", PROJECT_PATHS)
def test_a_path_inside_the_project_passes(line: str) -> None:
    assert problems(line) == []


def test_an_id_of_the_service_is_found() -> None:
    assert all(problems(line) for line in IDS)
    assert problems(SHORT_IDS) == []


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_text_is_read_whatever_it_is_written_in(
    tmp_path: Path, encoding: str
) -> None:
    """Windows PowerShell writes UTF-16 with > and Out-File."""
    line = CREDENTIALS["env-bare"]
    source = tmp_path / "notes.txt"
    source.write_text(f"first\n{line}\n", encoding=encoding)
    assert [bool(problems(x)) for x in text_of(source).splitlines()] == [False, True]
    source.write_bytes(line[:4].encode() + b"\0" + line[4:].encode())
    assert problems(text_of(source))


def test_no_text_of_the_repository_holds_a_nul() -> None:
    """Git takes such a file for a binary one and shows none of it."""
    assert [p for p in tracked() if b"\0" in p.read_bytes()] == []


@pytest.mark.parametrize("line", CREDENTIALS.values(), ids=CREDENTIALS.keys())
def test_a_credential_is_found(line: str) -> None:
    assert problems(line)


@pytest.mark.parametrize("line", REFERENCES)
def test_a_name_that_is_given_no_value_passes(line: str) -> None:
    assert problems(line) == []


@pytest.mark.parametrize("line", ADDRESSES.values(), ids=ADDRESSES.keys())
def test_an_address_on_a_domain_of_someone_is_found(line: str) -> None:
    assert [p for p in problems(line) if p.startswith("address ")]


@pytest.mark.parametrize("line", EXAMPLE_ADDRESSES)
def test_an_address_for_examples_passes(line: str) -> None:
    assert problems(line) == []


def test_an_allowlisted_line_passes() -> None:
    line = next(iter(CREDENTIALS.values()))
    assert problems(line + "  # " + ALLOW) == []


def test_the_files_kept_as_published_are_there() -> None:
    """A list of exceptions that names a file no longer there hides
    nothing, but a moved copy would take its exception along unseen."""
    for name in NOTICES | UNSEEN_KEPT:
        assert (ROOT / name).is_file(), name


# A cookie that opens nothing: the time zone the browser shows.
OPENS_NOTHING = {"mailbox_ui_zone"}


def test_the_cookies_of_every_package_are_known_as_credentials() -> None:
    """A session pasted with its cookie signs in, so a package that names
    a new cookie adds it to the rule."""
    named = {
        cookie
        for path in repository_files()
        if path.suffix == ".py" and "src" in path.parts
        for cookie in re.findall(
            r'^\w*COOKIE\w*(?:: \w+)? = "(\w+)"', path.read_text("utf-8"), re.M
        )
    }
    assert {"mailbox_ui_session", "mailbox_cockpit_session"} | OPENS_NOTHING <= named
    for cookie in named - OPENS_NOTHING:
        assert credentials(f"{cookie}=" + "Zq7xW2pL9mN4vB8k"), cookie
