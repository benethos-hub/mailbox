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

from pathlib import Path

import pytest

from .content_helpers import (
    ADDRESSES,
    ALLOW,
    ALLOW_UNSEEN,
    CREDENTIALS,
    EXAMPLE_ADDRESSES,
    NOTICES,
    REFERENCES,
    UNSEEN_KEPT,
    problems,
    unseen,
)
from .repository_helpers import ROOT, tracked


def test_the_repository_holds_none_of_it() -> None:
    files = tracked()
    assert len(files) > 500, "git listed too few files to be this repository"
    hits = []
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        text = path.read_bytes().decode("utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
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
    text = path.read_bytes().decode("utf-8", errors="replace")
    return [
        f"{number}: {code}"
        for number, line in enumerate(text.split("\n"), 1)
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


@pytest.mark.parametrize(
    "line",
    [
        "C:" + "\\Users\\someone\\project",
        "D:/" + "Users/someone/x",
        "/" + "Users/someone/project",
        "/" + "home/someone/.local",
        "sh /" + "mnt/d/projects/x/setup.sh",
        "/" + "c/Users/someone/project",
        "cd /" + "d/projects/mailbox",
        "D:" + "\\projects\\mailbox\\data",
        "d:" + "/projects/mailbox",
        "/" + "root/.ssh/id_ed25519",
        "\\\\" + "wsl.localhost\\Ubuntu\\home\\someone",
        "\\\\" + "wsl$\\Ubuntu\\srv",
    ],
)
def test_a_path_of_a_machine_is_found(line: str) -> None:
    assert problems(line)


@pytest.mark.parametrize(
    "line",
    [
        "containers/production/mailbox-service/secrets/master.key",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "      - ./caddy.d:/etc/caddy/caddy.d:ro",
        r"re.compile(r'\d:\d')",
        "see https://example.org/home/page",
    ],
)
def test_a_path_inside_the_project_passes(line: str) -> None:
    assert problems(line) == []


def test_an_id_of_the_service_is_found() -> None:
    assert problems("account " + "acc" + "_" + "3f9a" * 16)
    assert problems("token " + "tok" + "_" + "0b1c" * 16)
    assert problems("account acc_1, message m1, the commit 3f9a0b1c") == []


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
