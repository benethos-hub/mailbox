"""The layout of the MCP package, checked instead of only written down
(docs/REFACTORING.md 10.2 and 10.3).

Each folder imports only the lines below its own. A folder is reached
through its ``__init__.py``, and inside it each module imports only what
lies below. Each library has one home.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from benethos_mailbox_mcp.tools import TOOLS

from .repository_helpers import ROOT as REPOSITORY

PACKAGE = "benethos_mailbox_mcp"
ROOT = Path(__file__).resolve().parents[1] / "src" / PACKAGE

# The folders and modules of the package in lines, the top first.
LINES = (
    {"cli"},
    {"programs"},
    {"serving"},
    {"callers", "tools"},
    {"rendering", "attach"},
    {"service"},
    {"settings"},
    {"errors"},
)
# The same inside each folder, its entry left out.
FOLDER_LINES = {
    "cli": ({"options", "others", "log"},),
    # Each program a folder of its own, oauth on top of pass-through.
    "programs": ({"oauth"}, {"passthrough", "token"}),
    "serving": (
        {"catalogue", "http", "stdio"},
        {"server", "door"},
        {"rights", "guards", "wording", "sessions", "writing"},
        {"instance"},
        {"listeners"},
    ),
    "callers": ({"store"}, {"caller", "way", "protected"}),
    "tools": (
        {"accounts"},
        {"reading", "writing", "drafts", "sending", "status"},
        {"compose", "handover"},
        {"base", "answered", "turns"},
    ),
    "rendering": ({"mail", "outbox", "pdf"}, {"answers", "images", "marker"}),
    "attach": ({"sources"}, {"fetch", "folders"}, {"refusals"}),
    "service": ({"client", "models"},),
    "settings": ({"base", "seen"}, {"config"}, {"fields"}),
}
# Where each library may be imported: a module, or a folder with all its
# modules.
LIBRARY_HOMES = {
    # The REST client, and its records and errors. The server speaks no
    # HTTP to the service itself: httpx fetches a file to attach alone.
    "benethos_mailbox_client": {"service", "errors"},
    "httpx": {"attach"},
    "pypdfium2": {"rendering.pdf"},
    "starlette": {"serving", "callers.protected"},
    "uvicorn": {"serving.http"},
    "mcp": {"serving", "callers.protected", "errors", "tools.base"},
    # The folders of the operating system and the settings file come from
    # the common package.
    "platformdirs": set(),
    "pydantic_settings": set(),
    # TypedDict for pydantic before Python 3.12.
    "typing_extensions": {"rendering.answers"},
}
# Libraries used across the modules: the records of the tool arguments,
# the async runtime, the shared package.
UNHOMED = {"pydantic", "anyio", "benethos_mailbox_common"}


def _modules() -> list[tuple[str, Path]]:
    """Every module as its dotted name below the package: ``server``,
    ``tools.reading``, ``tools`` for ``tools/__init__.py``."""
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        parts = list(path.relative_to(ROOT).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        if parts and parts != ["__main__"]:
            found.append((".".join(parts), path))
    return found


def _imports(name: str, path: Path) -> list[tuple[str, int]]:
    """What the module imports, as dotted names: ours below the package,
    a library by its full name with a ``!`` in front."""
    package = name.split(".")[:-1] if path.name != "__init__.py" else name.split(".")
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [("!" + alias.name, node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if not node.level:
                module = node.module or ""
                if module.startswith(PACKAGE + "."):
                    found.append((module[len(PACKAGE) + 1 :], node.lineno))
                elif module != "__future__":
                    found.append(("!" + module, node.lineno))
                continue
            base = package[: len(package) - node.level + 1]
            target = ".".join([*base, *([node.module] if node.module else [])])
            if node.module:
                found.append((target, node.lineno))
            # ``from . import x`` imports a module by name.
            for alias in node.names:
                sub = f"{target}.{alias.name}" if target else alias.name
                if _is_module(sub):
                    found.append((sub, node.lineno))
    return found


def _is_module(dotted: str) -> bool:
    base = ROOT.joinpath(*dotted.split("."))
    return base.with_suffix(".py").exists() or (base / "__init__.py").exists()


def _line(lines: tuple[set[str], ...], part: str) -> int | None:
    return next((n for n, line in enumerate(lines) if part in line), None)


def _offered(folder: str) -> set[str]:
    """The names a folder's ``__init__.py`` lists in ``__all__``."""
    tree = ast.parse((ROOT / folder / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            return set(ast.literal_eval(node.value))
    return set()


def _home(name: str, homes: set[str]) -> bool:
    """Whether the module ``name`` is one of ``homes`` or in a folder of
    them."""
    return any(name == home or name.startswith(home + ".") for home in homes)


def test_every_module_is_in_a_line() -> None:
    modules = [name for name, _ in _modules()]
    top = {name.split(".")[0] for name in modules}
    assert top == set().union(*LINES)
    folders = {name.split(".")[0] for name in modules if "." in name}
    assert folders == set(FOLDER_LINES)
    for folder, lines in FOLDER_LINES.items():
        inside = {
            name.split(".")[1] for name in modules if name.startswith(folder + ".")
        }
        assert inside == set().union(*lines), folder


def test_a_module_imports_only_lines_below() -> None:
    violations = []
    for name, path in _modules():
        own = _line(LINES, name.split(".")[0])
        for imported, line in _imports(name, path):
            if imported.startswith("!") or not imported:
                continue
            first = imported.split(".")[0]
            other = _line(LINES, first)
            if first == name.split(".")[0] or other is None or own is None:
                continue
            if other <= own:
                violations.append(f"{name}:{line} imports {imported}")
    assert not violations, "against the lines:\n  " + "\n  ".join(violations)


def test_the_document_draws_the_lines_the_code_keeps() -> None:
    """The block of docs/mailbox-mcp/ARCHITECTURE.md 3.3 names the
    modules of LINES, line for line."""
    text = (REPOSITORY / "docs" / "mailbox-mcp" / "ARCHITECTURE.md").read_text(
        encoding="utf-8"
    )
    block = text.split("each importing only lines below:", 1)[1]
    block = block.split("```", 2)[1]
    drawn = tuple(
        {name.strip() for name in row.split("·")}
        for row in block.splitlines()
        if row.strip()
    )
    assert drawn == LINES


def test_inside_a_folder_each_module_imports_only_below() -> None:
    violations = []
    for name, path in _modules():
        folder, _, own_name = name.partition(".")
        if not own_name:
            continue
        own = _line(FOLDER_LINES[folder], own_name.split(".")[0])
        for imported, line in _imports(name, path):
            if not imported.startswith(folder + "."):
                continue
            # Inside a program's own folder.
            if imported.split(".")[1] == own_name.split(".")[0]:
                continue
            other = _line(FOLDER_LINES[folder], imported.split(".")[1])
            if other is not None and own is not None and other <= own:
                violations.append(f"{name}:{line} imports {imported}")
    assert not violations, "against the lines:\n  " + "\n  ".join(violations)


def test_a_folder_is_reached_through_its_entry() -> None:
    """A module outside a folder imports what the folder's
    ``__init__.py`` offers, never a module in it, but for one the entry
    offers as a namespace in ``__all__`` (ARCHITECTURE 5.3, 5.4)."""
    violations = []
    for name, path in _modules():
        for imported, line in _imports(name, path):
            folder, _, inner = imported.partition(".")
            if not inner or folder not in FOLDER_LINES or name.split(".")[0] == folder:
                continue
            if inner.split(".")[0] not in _offered(folder):
                violations.append(f"{name}:{line} imports {imported}")
    assert not violations, "a module inside a folder:\n  " + "\n  ".join(violations)


def test_each_library_has_one_home() -> None:
    violations = []
    for name, path in _modules():
        for imported, line in _imports(name, path):
            if not imported.startswith("!"):
                continue
            library = imported[1:].split(".")[0]
            homes = LIBRARY_HOMES.get(library)
            if homes is not None and not _home(name, homes):
                violations.append(f"{name}:{line} imports {imported[1:]}")
    assert not violations, "library outside its home:\n  " + "\n  ".join(violations)


def test_every_library_has_a_home_or_a_reason() -> None:
    """A library without a home could be imported anywhere: each one the
    server imports is in ``LIBRARY_HOMES`` or in ``UNHOMED``."""
    loose = sorted(
        {
            f"{top} ({name}:{line})"
            for name, path in _modules()
            for imported, line in _imports(name, path)
            if imported.startswith("!")
            for top in [imported[1:].split(".")[0]]
            if top not in sys.stdlib_module_names
            and top not in LIBRARY_HOMES
            and top not in UNHOMED
        }
    )
    assert not loose, "a library without a home:\n  " + "\n  ".join(loose)


def test_the_command_line_leaves_the_tools_to_the_server() -> None:
    """What the token may do and the tools are ``serving``'s: the command
    line chooses the program, and the program starts the server there."""
    imported = [
        found
        for name, path in _modules()
        if name.split(".")[0] in ("cli", "programs")
        for found, _ in _imports(name, path)
    ]
    assert not [name for name in imported if name.split(".")[0] == "tools"]


# Hard limits (docs/mailbox-service/ARCHITECTURE.md 15): what grows beyond them is split
# by subject.
MAX_LINES = 500
MAX_METHODS = 30


def test_modules_and_classes_stay_small() -> None:
    """The package and its tests."""
    tests = Path(__file__).resolve().parent
    violations = []
    for path in sorted([*ROOT.rglob("*.py"), *tests.rglob("*.py")]):
        text = path.read_text("utf-8")
        name = path.relative_to(tests.parent).as_posix()
        lines = len(text.splitlines())
        if lines > MAX_LINES:
            violations.append(f"{name}: {lines} lines")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.ClassDef):
                methods = sum(
                    isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                    for n in node.body
                )
                if methods > MAX_METHODS:
                    violations.append(f"{name}: {node.name} has {methods} methods")
    assert not violations, "beyond the limits:\n  " + "\n  ".join(violations)


def test_no_module_is_named_like_its_package() -> None:
    """The service of a package is service.py, and a module is never
    named like the package that holds it (ARCHITECTURE 5.6)."""
    named = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(ROOT.rglob("*.py"))
        if path.stem == path.parent.name
    ]
    assert not named, "named like its package:\n  " + "\n  ".join(named)


def test_a_tool_answers_text_a_result_or_a_named_answer() -> None:
    """JSON goes out as a TypedDict of answers.py, so its output schema
    names the fields (review 2026-11-17, finding 14)."""
    named = re.compile(r"(list\[)?answers\.\w+\]?")
    loose = [
        tool.fn.__name__
        for tool in TOOLS
        if (kind := str(tool.fn.__annotations__["return"])) not in ("ToolResult", "str")
        and not named.fullmatch(kind)
    ]
    assert loose == []
