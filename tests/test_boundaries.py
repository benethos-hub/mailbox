"""At a package boundary, values travel as named records
(docs/mailbox-service/ARCHITECTURE.md 9). For each package of the workspace, what it
offers is checked: an answer is no tuple and no dict, a parameter carries no type of a
package above it, a dataclass is frozen and slotted, a class is no NamedTuple and
a field of a dataclass holds no tuple of fixed length.

What a package offers: every module of a group of mailbox-common; what
mailbox-client exports, and the answer of each endpoint, which is a
method of both clients; what a package of the service, the MCP server or
the agents names in ``__all__``, all of a module it offers so, the public
methods of the domain services the web layer reaches through
``Services``, and the public methods of the classes the storage of the
service offers.

``ALLOWED`` names what stays as it is, and why. An entry that no longer
matches fails, so the list cannot grow stale."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .repository_helpers import ROOT

PACKAGES = ROOT / "packages"
SRC = {
    "common": PACKAGES / "mailbox-common/src/benethos_mailbox_common",
    "client": PACKAGES / "mailbox-client/src/benethos_mailbox_client",
    "service": PACKAGES / "mailbox-service/src/benethos_mailbox_service",
    "mcp": PACKAGES / "mailbox-mcp/src/benethos_mailbox_mcp",
    "agents": PACKAGES / "mailbox-agents/src/benethos_mailbox_agents",
}
# The packages above each one: their types are not its parameters.
ABOVE = {
    "common": (
        "benethos_mailbox_service",
        "benethos_mailbox_mcp",
        "benethos_mailbox_client",
        "benethos_mailbox_agents",
    ),
    "client": (
        "benethos_mailbox_service",
        "benethos_mailbox_mcp",
        "benethos_mailbox_agents",
    ),
    "service": ("benethos_mailbox_mcp", "benethos_mailbox_agents"),
    "mcp": ("benethos_mailbox_service", "benethos_mailbox_agents"),
    "agents": ("benethos_mailbox_service", "benethos_mailbox_mcp"),
}
# What an answer may not be. Call[T] of the client is judged by T.
UNNAMED = re.compile(r"^(tuple|dict|Mapping|MutableMapping)\b|^(list|Sequence)\[dict")

ALLOWED = {
    # The body of a request as the API takes it, for create_draft and
    # send_message: the JSON the route describes.
    "client endpoints/compose.py message_body": "a request body",
    # Lookups by a key, not a record with fields.
    "service assembly/providers.py build_oauth": "a client per provider",
    "service domain/sync/service.py SyncService.follow": "new place per message id",
    "service domain/sync/service.py SyncService.natives": "provider id per message id",
    "service domain/sync/service.py SyncService.thread_ids": "thread per message id",
    "service domain/system/status.py StatusService.healths": "health per account id",
    "service data/protocols/http/api.py standard_refusals": "error per status",
    # A sequence of names, as a list is, not a record with fields.
    "service domain/rights/permissions.py of_scope": "the operations of a name",
    "agents contract/paths.py from_top": "the folders above a path",
    # Free JSON: the settings of an account as the API and the store hold
    # them, and an answer of a JMAP server.
    "service data/providers/registry.py settings_defaults": "account settings",
    "service data/providers/registry.py settings_from_servers": "account settings",
    "service data/providers/imap/connect.py settings_from": "account settings",
    "service data/providers/jmap/connect.py settings_from": "account settings",
    "service data/providers/pop3/provider.py settings_from": "account settings",
    "service data/protocols/jmap/answers.py result": "a JMAP answer",
    # Filled during one pass of the sync, then applied at once.
    "service data/storage/index.py IndexChanges": "built up, then applied",
    # Fields of a model, which each provider spreads into its own with
    # what only it knows.
    "service data/mail/convert.py summary_fields": "fields of a model",
    "service data/mail/convert.py thread_fields": "fields of a model",
    "service data/mail/convert.py message_fields": "fields of a model",
    # Pairs as their reader takes them: a value and its label for a form's
    # choice, a name and its value for a query string.
    "service data/models/connections.py SettingField": "value and label",
    "service data/protocols/oauth/values.py Endpoints": "query pairs",
    # Every agent by its name, a lookup the command line and the
    # readiness check go through.
    "agents contract/registry.py discover": "agents by name",
    # Lookups of the message index by a key, one implementation each.
    "service data/storage/index.py InMemoryMessageIndexRepository.by_native": (
        "entry per native id"
    ),
    "service data/storage/index.py InMemoryMessageIndexRepository.folder_states": (
        "state per folder"
    ),
    "service data/storage/index.py InMemoryMessageIndexRepository.thread": (
        "thread per message id"
    ),
    "service data/storage/index.py InMemoryMessageIndexRepository.threads_of": (
        "thread per message id"
    ),
    "service data/storage/index.py MessageIndexRepository.by_native": (
        "entry per native id"
    ),
    "service data/storage/index.py MessageIndexRepository.folder_states": (
        "state per folder"
    ),
    "service data/storage/index.py MessageIndexRepository.thread": (
        "thread per message id"
    ),
    "service data/storage/index.py MessageIndexRepository.threads_of": (
        "thread per message id"
    ),
    "service data/storage/sql/index.py SqlMessageIndexRepository.by_native": (
        "entry per native id"
    ),
    "service data/storage/sql/index.py SqlMessageIndexRepository.folder_states": (
        "state per folder"
    ),
    "service data/storage/sql/index.py SqlMessageIndexRepository.thread": (
        "thread per message id"
    ),
    "service data/storage/sql/index.py SqlMessageIndexRepository.threads_of": (
        "thread per message id"
    ),
    # The rows of each table an export wrote or read, by its name.
    "common storage/export.py export_records": "rows by table",
    "common storage/export.py import_records": "rows by table",
    # What libpq is told of TLS, the keywords it takes, handed to it as
    # they are.
    "common storage/server_engine.py tls_arguments": "the arguments of libpq",
    # The state of one token while the MCP server runs, changed as its
    # rights are asked again and as its requests come and go.
    "mcp callers/caller.py Caller": "a caller's state while it runs",
    # A sequence of the old steps still due, as a list is.
    "service data/storage/sqlite/migrations/registry.py MigrationRegistry.pending": (
        "a sequence"
    ),
}


@dataclass(frozen=True, slots=True)
class Offered:
    """A function, a method or a class a package offers."""

    package: str
    module: str  # relative to the package's source
    name: str  # Class.method for a method
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef

    @property
    def key(self) -> str:
        return f"{self.package} {self.module} {self.name}"


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text("utf-8"))


def _defined(package: str, path: Path, names: set[str] | None) -> Iterator[Offered]:
    """The public functions and classes of a module, or those of ``names``."""
    module = path.relative_to(SRC[package]).as_posix()
    for node in _tree(path).body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        if node.name.startswith("_") or (names is not None and node.name not in names):
            continue
        yield Offered(package, module, node.name, node)


def _namespaces(
    package: str, init: Path, node: ast.ImportFrom, names: set[str]
) -> Iterator[Offered]:
    """A module offered as a namespace, ``from . import compose``: all it
    defines in public. A package offered so has its own ``__init__.py``,
    read on its own."""
    for alias in node.names:
        module = init.parent / f"{alias.name}.py"
        if (alias.asname or alias.name) in names and module.is_file():
            yield from _defined(package, module, None)


def _exported(package: str) -> Iterator[Offered]:
    """What each ``__init__.py`` names in ``__all__``, where it is defined."""
    for init in sorted(SRC[package].rglob("__init__.py")):
        tree = _tree(init)
        names: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                getattr(target, "id", "") == "__all__" for target in node.targets
            ):
                names = set(ast.literal_eval(node.value))
        yield from _defined(package, init, names)
        for node in tree.body:
            if not (isinstance(node, ast.ImportFrom) and node.level == 1):
                continue
            if node.module is None:
                yield from _namespaces(package, init, node, names)
                continue
            taken = {a.name for a in node.names if (a.asname or a.name) in names}
            base = init.parent / (node.module or "").replace(".", "/")
            for path in (base.with_suffix(".py"), base / "__init__.py"):
                if taken and path.is_file():
                    yield from _defined(package, path, taken)


def _domain_services() -> Iterator[Offered]:
    """The public methods of the domain's classes that ``Services`` holds."""
    root = SRC["service"]
    tree = _tree(root / "assembly/services.py")
    holder = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Services"
    )
    held = {
        ast.unparse(item.annotation).split("|")[0].strip()
        for item in holder.body
        if isinstance(item, ast.AnnAssign)
    }
    for path in sorted((root / "domain").rglob("*.py")):
        for cls in _defined("service", path, held):
            assert isinstance(cls.node, ast.ClassDef)
            for item in cls.node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    if not item.name.startswith("_"):
                        name = f"{cls.name}.{item.name}"
                        yield Offered("service", cls.module, name, item)


def _storage_methods() -> Iterator[Offered]:
    """The public methods of the classes the storage of the service
    offers, which the backup, the move and the assembly call."""
    init = SRC["service"] / "data/storage/__init__.py"
    for item in _exported("service"):
        if not (
            isinstance(item.node, ast.ClassDef)
            and item.module.startswith("data/storage/")
        ):
            continue
        for node in item.node.body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if not node.name.startswith("_"):
                    name = f"{item.name}.{node.name}"
                    yield Offered("service", item.module, name, node)
    assert init.is_file()


def offered() -> list[Offered]:
    found: list[Offered] = []
    common = SRC["common"]
    for group in sorted(p for p in common.iterdir() if (p / "__init__.py").is_file()):
        for path in sorted(group.glob("*.py")):
            found += _defined("common", path, None)
    found += _exported("client")
    for path in sorted((SRC["client"] / "endpoints").glob("*.py")):
        found += [
            item
            for item in _defined("client", path, None)
            if isinstance(item.node, ast.FunctionDef)
            and ast.unparse(item.node.returns or ast.Constant(None)).startswith("Call[")
        ]
    for path in sorted((SRC["client"] / "models").glob("*.py")):
        found += _defined("client", path, None)
    found += _exported("service")
    found += _domain_services()
    found += _storage_methods()
    found += _exported("mcp")
    found += _exported("agents")
    unique = {item.key: item for item in found}
    return sorted(unique.values(), key=lambda item: item.key)


def _answer(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """The answer, when it is a tuple or a dict."""
    if node.returns is None:
        return None
    text = ast.unparse(node.returns)
    if called := re.fullmatch(r"Call\[(.*)\]", text):
        text = called.group(1)
    parts = [part.strip() for part in text.split("|")]
    return text if any(UNNAMED.match(part) for part in parts) else None


def _not_frozen_and_slotted(node: ast.ClassDef) -> bool:
    for decorator in node.decorator_list:
        text = ast.unparse(decorator)
        if text.split("(")[0] in ("dataclass", "dataclasses.dataclass"):
            return not ("frozen=True" in text and "slots=True" in text)
    return False


def _positional(annotation: ast.expr) -> bool:
    """Whether an annotation holds a tuple of fixed length, such as
    ``tuple[str, str]``, read by position. ``tuple[str, ...]`` is a
    sequence, as a list is."""
    for node in ast.walk(annotation):
        if not (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id in ("tuple", "Tuple")
        ):
            continue
        items = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if not any(isinstance(i, ast.Constant) and i.value is Ellipsis for i in items):
            return True
    return False


def _class_breach(node: ast.ClassDef) -> str | None:
    if any(ast.unparse(base).endswith("NamedTuple") for base in node.bases):
        return "a tuple, not a record"
    if _not_frozen_and_slotted(node):
        return "a dataclass not frozen and slotted"
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and _positional(item.annotation):
            field = ast.unparse(item.target)
            return f"holds {field}: {ast.unparse(item.annotation)}"
    return None


def _breaches() -> dict[str, str]:
    found = {}
    for item in offered():
        node = item.node
        if isinstance(node, ast.ClassDef):
            if why := _class_breach(node):
                found[item.key] = why
            continue
        if answer := _answer(node):
            found[item.key] = f"answers {answer}"
        for argument in node.args.args + node.args.kwonlyargs:
            text = ast.unparse(argument.annotation) if argument.annotation else ""
            if any(name in text for name in ABOVE[item.package]):
                found[item.key] = f"takes {argument.arg}: {text}"
    return found


def test_values_cross_a_boundary_as_named_records() -> None:
    breaches = _breaches()
    unnamed = [f"{key}: {why}" for key, why in breaches.items() if key not in ALLOWED]
    assert not unnamed, "a tuple, a dict or a loose dataclass:\n  " + "\n  ".join(
        unnamed
    )


def test_every_exception_is_still_needed() -> None:
    stale = sorted(set(ALLOWED) - set(_breaches()))
    assert not stale, "remove from ALLOWED:\n  " + "\n  ".join(stale)


def test_the_check_reaches_every_package() -> None:
    """Each package offers something the check looks at, so a moved
    folder cannot leave one unchecked."""
    assert {item.package for item in offered()} == set(SRC)
    names = {item.key for item in offered()}
    assert "client models/messages.py Message" in names
    assert "service domain/users/totp.py TotpService.begin" in names
    assert "common values/text.py joined" in names
    assert "service data/mail/compose.py references" in names
    assert "agents logbook/catalogue/worker.py PassDone" in names


# What the rule below found when it came and when it came to look into the
# modules, left for a change of its own (2026-10-29, 2026-12-23).
PASSED_ON = {
    ("service", "data/protocols/imap/__init__.py", "Server"),
    # Stays: the contract is the one door of an agent, and an agent takes
    # PREFIX alone from the settings (test_layer_rules.py of the agents).
    ("agents", "contract/__init__.py", "KEYWORD_FORM"),
}


def _taken_there(init: Path, taken: ast.ImportFrom, name: str) -> bool:
    """Whether the module of its own that ``init`` takes ``name`` from has
    it from another package beside or above the one of ``init``. A name of
    another distribution is a library's behind the module that wraps it."""
    parts = (taken.module or "").split(".")
    module = init.parent.joinpath(*parts).with_suffix(".py")
    # How many levels up from there leave the package.
    beyond = len(parts) + 1
    if not module.is_file():
        module, beyond = init.parent.joinpath(*parts, "__init__.py"), beyond + 1
    if taken.level != 1 or not module.is_file():
        return False
    return any(
        name in {alias.asname or alias.name for alias in node.names}
        and node.level >= beyond
        for node in _tree(module).body
        if isinstance(node, ast.ImportFrom)
    )


def _passed_on(init: Path) -> Iterator[str]:
    """The names of another package that ``init`` has in ``__all__``."""
    body = _tree(init).body
    names: set[str] = set()
    for node in body:
        if isinstance(node, ast.Assign) and any(
            getattr(target, "id", "") == "__all__" for target in node.targets
        ):
            names = set(ast.literal_eval(node.value))
    for node in body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                if name in names and (
                    node.level > 1 or _taken_there(init, node, alias.name)
                ):
                    yield name


def test_a_package_offers_no_name_of_another() -> None:
    """A name comes from where it is defined, or from its own package's
    ``__init__.py``, never through a third (ARCHITECTURE 6). An
    ``__init__.py`` that names in ``__all__`` what it imports from a
    package above it passes that package's name on, and so does one that
    takes the name from a module of its own that imported it there."""
    found = {
        (package, init.relative_to(root).as_posix(), name)
        for package, root in SRC.items()
        for init in root.rglob("__init__.py")
        for name in _passed_on(init)
    }
    violations = [f"{p}: {where} {name}" for p, where, name in found - PASSED_ON]
    assert not violations, "passes on a name of another package:\n  " + "\n  ".join(
        sorted(violations)
    )
    stale = sorted(PASSED_ON - found)
    assert not stale, f"remove from PASSED_ON: {stale}"
