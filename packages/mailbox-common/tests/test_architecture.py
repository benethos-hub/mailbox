"""The package stands below the others: it imports none of them, and
nothing but the standard library and the libraries named here. It is
made of groups: a module imports only inside its own and from the base
group, and a caller imports a module from its group, never deeper
(docs/mailbox-service/ARCHITECTURE.md 5.3 and 5.4)."""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

PACKAGE = "benethos_mailbox_common"
ROOT = Path(__file__).resolve().parents[1] / "src" / PACKAGE

# Where each library beyond the standard library may be imported.
LIBRARY_HOMES: dict[str, set[str]] = {
    "platformdirs": {"paths.folders"},
    # pydantic comes with pydantic-settings, for a validator of a field.
    "pydantic": {"settings.files"},
    "pydantic_settings": {"settings.files"},
    # The group storage checks for its libraries first, then each module
    # that speaks SQL, and the revisions run by Alembic.
    "sqlalchemy": {
        "storage.__init__",
        "storage.database",
        "storage.dialect",
        "storage.file_place",
        "storage.place",
        "storage.revision",
        "storage.revisions",
        "storage.rows",
        "storage.server_engine",
        "storage.server_lock",
        "storage.server_place",
        "storage.server_catalogue",
        "storage.server_provision",
        "storage.server_rights",
        "storage.shape",
        "storage.tables",
    },
    "alembic": {
        "storage.__init__",
        "storage._alembic.env",
        "storage.revision",
        "storage.revisions",
    },
}


def _imports(path: Path) -> list[tuple[str, int]]:
    """What the module imports from outside the package, by its top name."""
    found = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found += [(alias.name.split(".")[0], node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            found.append(((node.module or "").split(".")[0], node.lineno))
    return [(name, line) for name, line in found if name not in ("__future__", PACKAGE)]


def test_only_the_standard_library_and_the_named_libraries() -> None:
    violations = []
    for path in sorted(ROOT.rglob("*.py")):
        module = path.relative_to(ROOT).with_suffix("").as_posix().replace("/", ".")
        for name, line in _imports(path):
            if name in sys.stdlib_module_names:
                continue
            if module not in LIBRARY_HOMES.get(name, set()):
                violations.append(f"{module}:{line} imports {name}")
    assert not violations, "outside the allowed:\n  " + "\n  ".join(violations)


def test_modules_and_classes_stay_small() -> None:
    """The limits of the other packages (docs/mailbox-service/ARCHITECTURE.md
    15), for the package and for its tests."""
    large = []
    for path in sorted([*ROOT.rglob("*.py"), *Path(__file__).parent.rglob("*.py")]):
        text = path.read_text("utf-8")
        if (lines := len(text.splitlines())) > 500:
            large.append(f"{path.name}: {lines} lines")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.ClassDef):
                functions = ast.FunctionDef | ast.AsyncFunctionDef
                methods = sum(isinstance(n, functions) for n in node.body)
                if methods > 30:
                    large.append(f"{path.name}: {node.name} has {methods} methods")
    assert not large


def _groups() -> list[Path]:
    return sorted(p for p in ROOT.iterdir() if (p / "__init__.py").is_file())


def test_the_root_imports_no_group() -> None:
    """``import benethos_mailbox_common`` loads no group and no library."""
    tree = ast.parse((ROOT / "__init__.py").read_text("utf-8"))
    ours = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and (node.level or (node.module or "").startswith(PACKAGE))
    ]
    assert not ours
    assert {p.name for p in ROOT.glob("*.py")} == {"__init__.py"}


def test_a_group_offers_its_modules() -> None:
    """Its ``__all__`` names every module of the group, nothing else."""
    for group in _groups():
        modules = {p.stem for p in group.glob("*.py") if p.name != "__init__.py"}
        tree = ast.parse((group / "__init__.py").read_text("utf-8"))
        offered = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(getattr(t, "id", "") == "__all__" for t in node.targets)
        )
        assert set(offered) == modules, group.name


# The base group: everything about a time, which every other group may
# need. Another group imports it by its full name, as a caller outside
# does. It imports no other group itself.
BASE = "times"


def _crossings(group: Path) -> list[tuple[str, int]]:
    """The imports of the group's modules from another group: the module
    named, and the line."""
    found = []
    for path in sorted(group.rglob("*.py")):
        # A module in a folder of the group stays inside with a level more.
        inside = len(path.relative_to(group).parts)
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                named = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                named = [node.module or ""]
            elif isinstance(node, ast.ImportFrom) and node.level > inside:
                named = []
                outside = "." * node.level + (node.module or "")
                found.append((f"{path.name}: {outside}", node.lineno))
            else:
                continue
            found += [
                (f"{path.name}: {module}", node.lineno)
                for module in named
                if f"{module}.".startswith(f"{PACKAGE}.")
                and not f"{module}.".startswith(f"{PACKAGE}.{group.name}.")
            ]
    return found


def test_an_import_across_groups_is_seen_however_it_is_written(
    tmp_path: Path,
) -> None:
    group = tmp_path / "values"
    (group / "deep").mkdir(parents=True)
    lines = [
        f"import {PACKAGE}.storage.names",
        f"from {PACKAGE}.values_of_another import x",
        "from ..storage import names",
        f"from {PACKAGE}.values import text",
        "from . import text",
    ]
    (group / "one.py").write_text("\n".join(lines), encoding="utf-8")
    deep = "from ..text import plural\nfrom ...storage import names\n"
    (group / "deep" / "two.py").write_text(deep, encoding="utf-8")

    assert [(name.split(":")[0], line) for name, line in _crossings(group)] == [
        ("two.py", 2),
        ("one.py", 1),
        ("one.py", 2),
        ("one.py", 3),
    ]


def _from_base(imported: str) -> bool:
    module = imported.split(": ", 1)[1]
    return module == f"{PACKAGE}.{BASE}" or module.startswith(f"{PACKAGE}.{BASE}.")


def test_a_module_imports_only_inside_its_group() -> None:
    violations = [
        f"{group.name}/{imported}:{line}"
        for group in _groups()
        for imported, line in _crossings(group)
        if group.name == BASE or not _from_base(imported)
    ]
    assert not violations, "across groups:\n  " + "\n  ".join(violations)


def test_the_base_group_is_imported_by_its_full_name() -> None:
    """``from benethos_mailbox_common.times import stamps``, never a
    relative import across groups, which the test above finds as well."""
    assert (ROOT / BASE / "__init__.py").is_file()
    assert _from_base(f"x.py: {PACKAGE}.{BASE}")
    assert not _from_base(f"x.py: {PACKAGE}.storage")
    assert not _from_base(f"x.py: {PACKAGE}.{BASE}s")


def test_no_module_is_named_like_its_package() -> None:
    """The service of a package is service.py, and a module is never
    named like the package that holds it (ARCHITECTURE 5.6)."""
    named = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(ROOT.rglob("*.py"))
        if path.stem == path.parent.name
    ]
    assert not named, "named like its package:\n  " + "\n  ".join(named)


# The place of a database server: dialect.py, how SQL differs between
# the databases, and the modules of storage/ named server_*. A new
# server_* module is one of them without an edit.
DATABASES = {"sqlite", "postgresql"}
SERVER_WORDS = re.compile(r"\bpg_\w+|\bsqlstate\b|\bsslmode\b|\bdriver_connection\b")


def _in_server_place(name: str) -> bool:
    return name == "storage/dialect.py" or name.startswith("storage/server_")


def _names_a_database(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and node.value in DATABASES
    if isinstance(node, ast.ImportFrom):
        return (node.module or "").startswith("sqlalchemy.dialects")
    if isinstance(node, ast.Import):
        return any(alias.name.startswith("sqlalchemy.dialects") for alias in node.names)
    return False


def _reaches_a_server(node: ast.AST) -> bool:
    """A function, a code of failure, the TLS or the connection of the
    driver that only reaching a database server names."""
    text = (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else node.attr
        if isinstance(node, ast.Attribute)
        else node.id
        if isinstance(node, ast.Name)
        else None
    )
    return text is not None and bool(SERVER_WORDS.search(text))


def _outside_server_place(root: Path, rule: Callable[[ast.AST], bool]) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        name = path.relative_to(root).as_posix()
        if _in_server_place(name):
            continue
        found += [
            f"{name}:{node.lineno}"
            for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if rule(node)
        ]
    return found


def test_a_database_is_named_in_the_place_of_a_server_alone() -> None:
    found = _outside_server_place(ROOT, _names_a_database)
    assert found == [], "a database named outside its place:\n  " + "\n  ".join(found)


def test_only_the_place_of_a_server_reaches_it() -> None:
    found = _outside_server_place(ROOT, _reaches_a_server)
    assert found == [], "a server reached outside its place:\n  " + "\n  ".join(found)


@pytest.mark.parametrize(
    ("rule", "text"),
    [
        (_names_a_database, 'SCHEME = "postgresql"\n'),
        (_names_a_database, "from sqlalchemy.dialects import sqlite\n"),
        (_reaches_a_server, 'QUERY = "SELECT pg_backend_pid()"\n'),
        (_reaches_a_server, "MODE = connection.sslmode\n"),
    ],
)
def test_each_rule_finds_a_module_outside_the_place(
    tmp_path: Path, rule: Callable[[ast.AST], bool], text: str
) -> None:
    (tmp_path / "storage").mkdir()
    for name in ("storage/files.py", "storage/server_new.py", "storage/dialect.py"):
        (tmp_path / name).write_text(text, encoding="utf-8")

    assert _outside_server_place(tmp_path, rule) == ["storage/files.py:1"]
