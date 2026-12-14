"""The JavaScript packages the service ships, the UI's and those of the
page /ui/docs, against the lockfile that records them.

``assets/mailbox-service/vendor/package-lock.json`` is read by the
freshness report and by nothing else. Nothing installs from it, so
nothing keeps it true but this: a
version that moved in one place only would have the report watch a version the
UI does not ship.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .repository_helpers import ROOT

FOLDER = ROOT / "assets" / "mailbox-service" / "vendor"
HTMX = (
    ROOT
    / "packages/mailbox-service/src/benethos_mailbox_service/web/pages/static"
    / "vendor/htmx"
)
HTMX_NOTE = HTMX / "README.md"
SWAGGER = (
    ROOT
    / "packages/mailbox-service/src/benethos_mailbox_service/web/pages/docs"
    / "vendor/swagger-ui"
)
SWAGGER_NOTE = SWAGGER / "README.md"
ICONS = ROOT / "assets" / "mailbox-service" / "icons.py"


def _lock() -> dict[str, Any]:
    packages = json.loads((FOLDER / "package-lock.json").read_text("utf-8"))["packages"]
    return dict(packages)


def _named(pattern: str, text: str) -> str:
    found = re.search(pattern, text, re.M)
    assert found is not None, pattern
    return found.group(1)


def test_the_lockfile_records_what_the_ui_ships() -> None:
    """In dependencies, since the report hides what is only for development."""
    shipped = {
        "htmx.org": _named(r"^htmx (\d+\.\d+\.\d+),", HTMX_NOTE.read_text("utf-8")),
        "bootstrap-icons": _named(
            r'^VERSION = "(\d+\.\d+\.\d+)"$', ICONS.read_text("utf-8")
        ),
        "swagger-ui-dist": _named(
            r"^swagger-ui-dist (\d+\.\d+\.\d+),", SWAGGER_NOTE.read_text("utf-8")
        ),
    }
    assert _lock()[""]["dependencies"] == shipped


def test_the_manifest_and_the_lockfile_agree() -> None:
    manifest = json.loads((FOLDER / "package.json").read_text("utf-8"))
    assert manifest["private"] is True
    assert manifest["dependencies"] == _lock()[""]["dependencies"]


def test_each_entry_is_locked_at_its_version_from_the_npm_registry() -> None:
    """The report's action names no finding for an entry from anywhere else."""
    lock = _lock()
    for name, version in lock[""]["dependencies"].items():
        entry = lock[f"node_modules/{name}"]
        assert entry["version"] == version
        assert entry["resolved"].startswith(f"https://registry.npmjs.org/{name}/-/")


def test_htmx_is_the_file_of_its_npm_package() -> None:
    """A minified file cannot be read as a diff. Its digest, taken from the
    package on npm, says it is the released one."""
    recorded = _named(r"^([0-9a-f]{64})$", HTMX_NOTE.read_text("utf-8"))
    shipped = hashlib.sha256((HTMX / "htmx.min.js").read_bytes()).hexdigest()
    assert shipped == recorded


def test_swagger_ui_is_the_files_of_its_npm_package() -> None:
    """The bundle and its stylesheet, each with the digest of its file in
    the package on npm, in the order the note names them."""
    note = SWAGGER_NOTE.read_text("utf-8")
    recorded = re.findall(r"^([0-9a-f]{64})$", note, re.M)
    files = ["swagger-ui-bundle.js", "swagger-ui.css"]
    shipped = [hashlib.sha256((SWAGGER / f).read_bytes()).hexdigest() for f in files]
    assert recorded == shipped
