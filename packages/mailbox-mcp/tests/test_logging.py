"""The source of a line of the MCP server's log is its module: every
logger of the package is named by ``__name__``, as the service's are
(docs/mailbox-service/LOGGING.md 3 and 6)."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = "benethos_mailbox_mcp"
ROOT = Path(__file__).resolve().parents[1] / "src" / PACKAGE
# It names the loggers of libraries, to hold them at WARNING.
LIBRARIES = ROOT / "cli" / "log.py"


def _named_otherwise(path: Path) -> list[int]:
    """The lines of ``path`` where a logger is not named by ``__name__``."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        name = called.attr if isinstance(called, ast.Attribute) else None
        if name != "getLogger":
            continue
        by_module = (
            len(node.args) == 1
            and not node.keywords
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "__name__"
        )
        if not by_module:
            found.append(node.lineno)
    return found


def test_every_logger_takes_the_name_of_its_module() -> None:
    wrong = [
        f"{path.relative_to(ROOT).as_posix()}:{line}"
        for path in sorted(ROOT.rglob("*.py"))
        if path != LIBRARIES
        for line in _named_otherwise(path)
    ]
    assert wrong == []


def test_the_check_sees_a_logger_named_by_a_text(tmp_path: Path) -> None:
    module = tmp_path / "module.py"
    module.write_text(
        'import logging\nlogger = logging.getLogger("benethos_mailbox_mcp.server")\n',
        encoding="utf-8",
    )
    assert _named_otherwise(module) == [2]
