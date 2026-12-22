"""What the tests of the repository share: its root, its files, its
workflows and the organisation's workflows and actions they call."""

from __future__ import annotations

import codecs
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# The repository on GitHub, and its files as served raw from main.
REPOSITORY = "https://github.com/benethos-hub/mailbox"
RAW = "https://raw.githubusercontent.com/benethos-hub/mailbox/main/"
WORKFLOWS = ROOT / ".github" / "workflows"
# Where the organisation's reusable workflows and actions live.
ORG = "benethos-hub/.github/"


@cache
def repository_files() -> tuple[Path, ...]:
    """Every file of the repository as git lists it: the tracked ones and
    new ones .gitignore does not leave out. So a cache, a virtual
    environment or a database never counts."""
    git = shutil.which("git")
    if git is None:
        pytest.fail("the repository is read through git, which is missing")
    done = subprocess.run(
        [git, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        pytest.fail("the repository is read through git: not a git checkout")
    names = sorted(set(filter(None, done.stdout.decode().split("\0"))))
    return tuple(path for name in names if (path := ROOT / name).is_file())


# The kinds of files that are no text. The hook leaves out the same.
BINARY = frozenset({".png", ".jpg", ".ico"})


@cache
def tracked() -> tuple[Path, ...]:
    """The files of the repository that are text, by their kind and not by
    what they hold: a text with a NUL in it is read as well."""
    return tuple(p for p in repository_files() if p.suffix.lower() not in BINARY)


def text_of(path: Path) -> str:
    """The text of a file, also in UTF-16 as Windows PowerShell writes it.
    A NUL anywhere else is dropped, so it hides no word it stands in."""
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    return data.decode("utf-8", errors="replace").replace("\0", "")


def workflow_files(folder: Path = WORKFLOWS) -> list[Path]:
    """The workflows in ``folder``, by both endings GitHub runs."""
    return sorted(p for p in folder.iterdir() if p.suffix in {".yml", ".yaml"})


def read(name: str) -> str:
    """The text of the workflow file ``name``, such as ``ci.yml``."""
    return (WORKFLOWS / name).read_text("utf-8")


def job_of(text: str, name: str) -> str:
    """The lines of one job of a workflow, below the line that names it,
    blank lines inside it included."""
    found = re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", text, re.M)
    assert found, name
    return found.group(1)
