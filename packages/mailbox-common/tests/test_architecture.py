"""The package stands below the others: it imports none of them, and
nothing but the standard library and the libraries named here. It is
made of groups: a module imports only inside its own and from the base
group, and a caller imports a module from its group, never deeper
(docs/mailbox-service/ARCHITECTURE.md 5.3 and 5.4)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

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


def test_no_module_is_long() -> None:
    """The limit of the other packages (docs/mailbox-service/ARCHITECTURE.md 15)."""
    long = [
        f"{path.name}: {n}"
        for path in sorted(ROOT.rglob("*.py"))
        if (n := len(path.read_text("utf-8").splitlines())) > 500
    ]
    assert not long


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
    for path in sorted(group.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            if node.level > 1:
                found.append((f"{path.name}: {'.' * node.level}{module}", node.lineno))
            elif (
                not node.level
                and module.startswith(PACKAGE)
                and not module.startswith(f"{PACKAGE}.{group.name}")
            ):
                found.append((f"{path.name}: {module}", node.lineno))
    return found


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
