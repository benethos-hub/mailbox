"""docs/EXPERIMENTAL.md and the marks of the experimental features: every
place a list "Described in" names carries the mark, and every document
with the mark is named there."""

from __future__ import annotations

import re
from pathlib import Path

from .repository_helpers import REPOSITORY, ROOT, repository_files

EXPERIMENTAL = ROOT / "docs" / "EXPERIMENTAL.md"
# The one sentence every place carries, with its link to the document.
MARK = re.compile(
    r"\*\*Experimental:\*\* it may change a lot or go away\.\s+"
    r"\[What that means\]\(([^)]+)\)\."
)


def _described() -> dict[str, set[Path]]:
    """The places of each feature, as its list "Described in" names them."""
    text = EXPERIMENTAL.read_text("utf-8")
    places: dict[str, set[Path]] = {}
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        title, body = section.split("\n", 1)
        if "Described in:" not in body:
            continue
        listed = body.split("Described in:", 1)[1].split("\n## ", 1)[0]
        links = re.findall(r"^- \[[^\]]+\]\(([^)]+)\)", listed, re.M)
        places[title] = {(EXPERIMENTAL.parent / link).resolve() for link in links}
    return places


def _leads_to_the_document(path: Path, link: str) -> bool:
    if link.startswith(REPOSITORY):
        return link == f"{REPOSITORY}/blob/main/docs/EXPERIMENTAL.md"
    return (path.parent / link).resolve() == EXPERIMENTAL.resolve()


def test_the_document_names_two_features_with_their_places() -> None:
    places = _described()
    assert sorted(places) == ["Connected apps", "The cockpit of the agents"]
    for title, paths in places.items():
        assert paths, title
        assert all(path.is_file() for path in paths), title


def test_every_place_named_carries_the_mark() -> None:
    missing = []
    for paths in _described().values():
        for path in paths:
            links = MARK.findall(path.read_text("utf-8"))
            if not links or not all(_leads_to_the_document(path, x) for x in links):
                missing.append(path.relative_to(ROOT).as_posix())
    assert not missing, missing


def test_every_document_with_the_mark_is_named() -> None:
    """A mark cannot stay behind when a feature leaves the list."""
    named = set().union(*_described().values())
    marked = {
        path.resolve()
        for path in repository_files()
        if path.suffix == ".md" and MARK.search(path.read_text("utf-8"))
    }
    assert marked - named == set(), sorted(
        p.relative_to(ROOT).as_posix() for p in marked - named
    )
