"""docs/RELEASING.md held to the files it names: a list a step of the
release fills is where the step says."""

from __future__ import annotations

import ast
import re
import subprocess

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


def test_the_check_of_the_pins_names_every_compose_file_pinned_by_digest() -> None:
    """A compose file whose image is pinned by digest is named in step 1,
    so its digests are checked before a release."""
    tracked = subprocess.run(
        ["git", "ls-files", "containers"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    pinned = [
        path
        for path in tracked
        if re.fullmatch(r".*/compose[\w.-]*\.yaml", path)
        and re.search(r"^\s+image: \S+@sha256:", (ROOT / path).read_text("utf-8"), re.M)
    ]
    assert pinned, "no compose file pins an image by digest"
    step = re.sub(r"\s+", " ", _step(1))
    assert [path for path in pinned if f"`{path}`" not in step] == []


# The revisions of each package's schema and the test file that freezes
# them: after a release every one is in its RELEASED_REVISIONS.
REVISIONS = {
    "packages/mailbox-agents/src/benethos_mailbox_agents/store/revisions/versions": (
        "packages/mailbox-agents/tests/store/test_store_steps.py"
    ),
    "packages/mailbox-service/src/benethos_mailbox_service/data/storage/sql/"
    "revisions/versions": "packages/mailbox-service/tests/data/storage/"
    "test_sql_revisions.py",
}


def _released(path: str) -> set[int]:
    """The keys of ``RELEASED_REVISIONS`` in the test file at ``path``."""
    tree = ast.parse((ROOT / path).read_text("utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "RELEASED_REVISIONS"
            and isinstance(node.value, ast.Dict)
        ):
            return {ast.literal_eval(k) for k in node.value.keys if k is not None}
    raise AssertionError(f"{path} assigns no RELEASED_REVISIONS")


SEEDS = "packages/mailbox-service/tests/data/storage/seeds"


def test_the_newest_released_schema_has_a_seed() -> None:
    released = _released(
        "packages/mailbox-service/tests/data/storage/test_sql_revisions.py"
    )
    assert (ROOT / SEEDS / f"schema_{max(released)}.sql").is_file()


def _unfrozen(changelog: str, released: dict[str, set[int]]) -> list[str]:
    """The revision files no RELEASED_REVISIONS holds, when ``[Unreleased]``
    of ``changelog`` names nothing, as right after a release. Before
    that a new revision may wait for its release."""
    start = changelog.index("## [Unreleased]")
    end = changelog.index("\n## [", start + 1)
    if re.search(r"^### ", changelog[start:end], re.M):
        return []
    return [
        f"{folder}/{path.name}"
        for folder in REVISIONS
        for path in sorted((ROOT / folder).glob("r[0-9][0-9][0-9][0-9]_*.py"))
        if int(path.name[1:5]) not in released[folder]
    ]


def test_the_versions_step_names_every_settings_file_of_operation() -> None:
    """Each .env.example of containers/production that names
    MAILBOX_VERSION is set in step 2, also one left empty until then."""
    step = re.sub(r"\s+", " ", _step(2))
    named = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "containers/production").glob("*/.env.example")
        if re.search(r"^MAILBOX_VERSION=", path.read_text("utf-8"), re.M)
    }
    assert len(named) == 3, named
    for path in sorted(named):
        assert f"`{path}`" in step, path


def test_after_a_release_every_revision_is_frozen() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    released = {folder: _released(test) for folder, test in REVISIONS.items()}
    assert _unfrozen(changelog, released) == [], (
        "a revision shipped: put its fingerprint into RELEASED_REVISIONS"
    )


def test_a_revision_left_out_of_the_freeze_is_found() -> None:
    after_a_release = "## [Unreleased]\n\n## [9.9.9] - 2026-12-31\n"
    nothing = {folder: set[int]() for folder in REVISIONS}
    found = _unfrozen(after_a_release, nothing)
    assert any("r0005_baseline.py" in f for f in found)
    assert any("r0026_baseline.py" in f for f in found)
    assert _unfrozen("## [Unreleased]\n\n### Fixed\n\n## [1.0.0]\n", nothing) == []
