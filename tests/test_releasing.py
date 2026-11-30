"""docs/RELEASING.md held to the files it names: a list a step of the
release fills is where the step says."""

from __future__ import annotations

import ast
import re

from .repository_helpers import ROOT

RELEASING = ROOT / "docs/RELEASING.md"
# "`NAME` in `path`", across the line breaks of the document.
LIST_IN_FILE = re.compile(r"`([A-Z_]+)`\s+in\s+`([\w./-]+\.py)`")


def _step(number: int) -> str:
    text = RELEASING.read_text("utf-8")
    found = re.search(rf"^{number}\. (.*?)(?=^\d+\. |\Z)", text, re.M | re.S)
    assert found, f"RELEASING.md has no step {number}"
    return found.group(1)


def _assigned(path: str) -> set[str]:
    tree = ast.parse((ROOT / path).read_text("utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        if isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def test_the_freeze_of_the_schema_names_lists_that_exist() -> None:
    pairs = LIST_IN_FILE.findall(_step(4))
    assert len(pairs) >= 4, pairs
    for name, path in pairs:
        assert (ROOT / path).is_file(), path
        assert name in _assigned(path), f"{path} assigns no {name}"
