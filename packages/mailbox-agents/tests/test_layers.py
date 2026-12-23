"""Which part of the package may import which, read from the source.

The package is layered, see docs/mailbox-agents/ARCHITECTURE.md: the foundation, the
records, the contract and the state file, the two modules that talk to
the upstreams, the runtime, the agents, and the command line on top.
Every import statement counts, one inside a function or under
``TYPE_CHECKING`` included, since a deferred import is still a dependency.

A new top-level module or subpackage fails :func:`test_every_layer_has_a_row`
until it is given a row in :data:`MAY_IMPORT`. Within a layer any module may
import another, and no import may close a circle, which
:func:`test_no_import_closes_a_circle` holds.
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

from . import layers_helpers
from .layers_helpers import (
    PACKAGE,
    SOURCE,
    imports_of,
    layer,
    layer_of,
    module_from,
    modules,
    third_party,
)

# Which layers a layer may import, besides itself and the package root,
# which every module may read ``__version__`` from. Each row allows what the
# layer uses and no more. A change that needs another layer adds it here on
# purpose.
# What the runtime, the cockpit and the command line all stand on.
_BASE = frozenset({"errors", "logbook", "settings", "records", "contract", "store"})
MAY_IMPORT: dict[str, frozenset[str]] = {
    "errors": frozenset(),
    "logbook": frozenset(),
    "settings": frozenset({"errors"}),
    "records": frozenset(),
    "contract": frozenset({"errors", "records", "settings"}),
    "store": frozenset({"errors", "records"}),
    # The mailbox service, behind one module.
    "sources": frozenset({"errors", "records"}),
    # The model gateway, behind one module, and the evidence check.
    "llm": frozenset({"errors", "records"}),
    # The spans, behind one module.
    "telemetry": frozenset({"errors", "logbook", "settings"}),
    # The runtime holds every piece below it and hands an agent its context.
    "runtime": _BASE | {"llm", "telemetry"},
    # An agent sees the contract and the records, never the client, the
    # gateway, the state file or the runtime that holds them. settings for
    # PREFIX alone, which an agent's messages name settings by.
    "agents": frozenset({"errors", "records", "settings", "contract"}),
    # Scores an agent the way the runtime runs it, on a state file of its own.
    "evaluation": frozenset({"errors", "records", "contract", "store", "runtime"}),
    # The entrance over A2A: it is handed what classifies a message.
    # An application on a port of its own, behind one module.
    "serving": frozenset({"errors"}),
    "peers": frozenset({"records", "settings", "serving"}),
    # The pages of what every agent did, read through the store and runtime.
    "cockpit": _BASE | {"runtime", "serving"},
    # The top: it wires the upstreams, the state file and the runtime.
    "cli": _BASE
    | {"sources", "llm", "runtime", "evaluation", "telemetry", "peers", "cockpit"},
    "__main__": frozenset({"cli"}),
}

_STORE = "store/{}.py".format
# The parts of the source of mail that speak to the client.
_MAILBOX = (
    *("asking", "calls", "connecting", "mappers", "paging", "service", "writing"),
)
# The parts of the state file that speak SQLAlchemy.
_PARTS = (
    *("actions", "calls", "days", "examples", "items", "listing", "messages"),
    *("profile", "reader", "rows", "steps"),
)
# The revisions of the state file, each a module of its own.
_REVISIONS = (
    "revisions/versions/r0005_baseline",
    "revisions/versions/r0006_sends",
    "revisions/versions/r0007_waiting",
    "revisions/versions/r0008_examples",
    "revisions/versions/r0009_held",
    "revisions/versions/r0010_cut_off",
    "revisions/versions/r0011_counters",
    "revisions/versions/r0012_cursor_accounts",
)

# A dependency some modules may import and no other: the modules that are
# its interface to the rest of the package.
CONFINED: dict[str, frozenset[str]] = {
    # The output, the recorder, and the areas of the catalogue that set a
    # level of their own.
    "logging": frozenset(
        {
            "logbook/output.py",
            "logbook/activity.py",
            "logbook/catalogue/worker.py",
            "logbook/catalogue/feed.py",
            "logbook/catalogue/messages.py",
            "logbook/catalogue/actions.py",
            "logbook/catalogue/process.py",
        }
    ),
    # The state file before its revisions and to read: an old step is
    # handed the connection to run its statements on.
    "sqlite3": frozenset(map(_STORE, ("file", "reader", "migrations/migration"))),
    # The parts of the state file, its tables, its revisions.
    "sqlalchemy": frozenset(map(_STORE, (*_PARTS, "schema", "store", *_REVISIONS))),
    # A revision that changes no table, such as r0011, needs no alembic.
    "alembic": frozenset(map(_STORE, _REVISIONS))
    - {_STORE("revisions/versions/r0011_counters")},
    # The mailbox service, behind one package (decided 2026-11-30).
    "benethos_mailbox_client": frozenset(
        f"sources/mailbox/{name}.py" for name in _MAILBOX
    ),
    # What the programs of Mailbox share: the lines of the log, the masking
    # of secrets, text, settings, the storage of the state and the zone
    # of the cockpit.
    "benethos_mailbox_common": frozenset(
        {
            "errors/base.py",
            *("logbook/output.py", "logbook/activity.py"),
            *("logbook/catalogue/feed.py", "logbook/catalogue/worker.py"),
            *("runtime/calling.py", "runtime/handovers.py", "runtime/model.py"),
            *("settings/folders.py", "settings/model.py"),
            *("sources/mailbox/mappers.py", "sources/mailbox/service.py"),
            *("errors/state_file.py", "settings/database.py"),
            *("cli/session.py", "cli/status.py"),
            *map(_STORE, ("catalogue", "file", "items", "messages", "profile")),
            *map(_STORE, ("reader", "rows", "schema", "shape", "store")),
            *map(_STORE, ("revisions/__init__", "revisions/revision")),
            *("telemetry/otlp.py", "llm/gateway.py"),
            "contract/actor.py",
            *("agents/categorization/lists.py", "agents/categorization/summary.py"),
            "agents/categorization/alike.py",
            *("cli/__init__.py", "cli/report.py", "cli/storage.py"),
            *("cockpit/app.py", "cockpit/security.py", "cockpit/views.py"),
            *("cli/commands.py", "cockpit/days.py", "cockpit/templates.py"),
            "cockpit/overview.py",
        }
    ),
    "httpx": frozenset({"sources/mailbox/connecting.py", "llm/gateway.py"}),
    "prometheus_client": frozenset({"runtime/metrics.py"}),
    "opentelemetry": frozenset({"telemetry/otlp.py"}),
    "requests": frozenset({"telemetry/otlp.py"}),
    # The entrance over A2A and the server that opens its port, the one
    # socket besides the metrics, which prometheus_client opens.
    **dict.fromkeys(("a2a", "starlette"), frozenset({"peers/a2a.py"})),
    "uvicorn": frozenset({"serving/port.py"}),
    # asyncio throughout: anyio comes with httpx, the agents do not use it.
    "anyio": frozenset(),
    # The pages of the cockpit, on the framework of the mailbox service.
    "fastapi": frozenset({"cockpit/app.py", "cockpit/templates.py"}),
    "jinja2": frozenset({"cockpit/templates.py"}),
    # Its one home is the group settings of mailbox-common.
    "pydantic_settings": frozenset(),
    # The TLS context of the own CA: read in the settings, used by the two
    # modules that talk to an upstream.
    "ssl": frozenset(
        {"settings/model.py", "sources/mailbox/connecting.py", "llm/gateway.py"}
    ),
    # Nothing starts a process or opens a socket of its own, and no mail is
    # read or sent but through the mailbox service: no IMAP, no SMTP.
    "subprocess": frozenset(),
    "socket": frozenset(),
    "smtplib": frozenset(),
    "imaplib": frozenset(),
}

# A library any module may import, each with its reason.
UNHOMED = {
    # The records, the settings and every answer read are its models.
    "pydantic",
}

# contract/registry.py is the one module that reaches into the package by
# name, through importlib, to find the agents: no import statement shows it,
# so no row of MAY_IMPORT can.


@pytest.mark.parametrize(
    "path", modules(), ids=[p.relative_to(SOURCE).as_posix() for p in modules()]
)
def test_a_module_imports_only_the_layers_it_may(path: Path) -> None:
    own = layer_of(path)
    if own == "__init__":
        return  # the package root, which holds the version and nothing else
    allowed = MAY_IMPORT[own]
    wrong = [
        f"line {line}: {module}"
        for module, line in imports_of(path)
        if (target := layer(module)) not in ("", "__version__", own)
        and target not in allowed
    ]
    assert wrong == [], f"{own} may import {sorted(allowed)}"


@pytest.mark.parametrize(
    "path",
    [p for p in modules() if layer_of(p) == "agents"],
    ids=[
        p.relative_to(SOURCE).as_posix() for p in modules() if layer_of(p) == "agents"
    ],
)
def test_an_agent_imports_no_other_agent(path: Path) -> None:
    """Agents stand on their own: prompt, schema and rules are never shared."""
    parts = path.relative_to(SOURCE).parts
    own = f"{PACKAGE}.agents.{parts[1]}" if len(parts) > 2 else None
    for module, line in imports_of(path):
        if module.startswith(f"{PACKAGE}.agents."):
            assert own is not None and (
                module == own or module.startswith(f"{own}.")
            ), f"line {line}: {module}"


def test_a_row_allows_no_layer_unused() -> None:
    """A row allows what its layer imports and no more: a right left over
    would let a later import through unseen."""
    used: dict[str, set[str]] = {}
    for path in modules():
        own = layer_of(path)
        for module, _ in imports_of(path):
            target = layer(module)
            if target not in ("", "__version__", own):
                used.setdefault(own, set()).add(target)
    unused = {
        row: sorted(allowed - used.get(row, set()))
        for row, allowed in MAY_IMPORT.items()
        if allowed - used.get(row, set())
    }
    assert unused == {}


# The layers that offer their names in their __init__.py: a module of
# another layer imports the layer, never one of its modules.
OFFERING = frozenset(
    {"contract", "records", "errors", "logbook", "settings", "store"}
    | {"telemetry", "peers", "cli"}
)
# The one deep import on purpose: the spans are opened by the command
# line alone.
THROUGH = frozenset({("cli/session.py", f"{PACKAGE}.telemetry.otlp")})


def test_a_layer_that_offers_its_names_is_imported_through_them() -> None:
    deep = {
        (path.relative_to(SOURCE).as_posix(), module)
        for path in modules()
        for module, _ in imports_of(path)
        if len(parts := module.split(".")) > 2
        and parts[1] in OFFERING
        and parts[1] != layer_of(path)
    }
    assert deep == THROUGH


def _not_offered(path: Path) -> list[str]:
    """What ``path`` takes from the entry of another layer that the entry
    does not offer, such as a module beside its names."""
    return [
        f"line {node.lineno}: {alias.name} from {name}"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom)
        and (name := module_from(path, node)).count(".") == 1
        and layer(name) in OFFERING - {layer_of(path)}
        for alias in node.names
        if alias.name not in importlib.import_module(name).__all__
    ]


def test_a_layer_offers_what_others_take_from_it() -> None:
    taken = {
        path.relative_to(SOURCE).as_posix(): found
        for path in modules()
        if (found := _not_offered(path))
    }
    assert taken == {}


def test_a_module_taken_from_an_entry_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check itself: ``store.days`` counts no dots more than a name of
    the entry, and stays a module the entry does not offer."""
    (tmp_path / "cockpit").mkdir()
    probe = tmp_path / "cockpit" / "probe.py"
    probe.write_text("from ..store import Store, days\n", encoding="utf-8")
    monkeypatch.setattr(layers_helpers, "SOURCE", tmp_path)

    assert _not_offered(probe) == [f"line 1: days from {PACKAGE}.store"]


# The package of the mailbox service: the rest of the package imports it,
# never one of its modules, so it stays the one seam to the service.
MAILBOX = f"{PACKAGE}.sources.mailbox"


def test_the_mailbox_service_is_imported_through_its_package() -> None:
    deep = {
        (path.relative_to(SOURCE).as_posix(), module)
        for path in modules()
        for module, _ in imports_of(path)
        if module.startswith(f"{MAILBOX}.")
        and not path.relative_to(SOURCE).as_posix().startswith("sources/mailbox/")
    }
    assert deep == set()


def test_every_layer_has_a_row() -> None:
    """A module or subpackage added without deciding where it sits fails here."""
    layers = {layer_of(path) for path in modules()} - {"__init__"}
    assert layers == set(MAY_IMPORT)


@pytest.mark.parametrize(("dependency", "homes"), CONFINED.items())
def test_a_confined_dependency_is_imported_in_its_homes_alone(
    dependency: str, homes: frozenset[str]
) -> None:
    importers = {
        path.relative_to(SOURCE).as_posix()
        for path in modules()
        if dependency in third_party(path)
    }
    assert importers == homes


def _loose(paths: list[Path]) -> list[str]:
    """The libraries ``paths`` import that have no home and no reason."""
    known = CONFINED.keys() | UNHOMED | sys.stdlib_module_names | {PACKAGE}
    return sorted({name for path in paths for name in third_party(path)} - known)


def test_every_library_has_a_home_or_a_reason() -> None:
    """A library without a home could be imported anywhere."""
    assert _loose(modules()) == []


def test_a_library_without_a_home_is_found(tmp_path: Path) -> None:
    """The check itself, on a module that imports one nobody decided on."""
    probe = tmp_path / "probe.py"
    probe.write_text("import json\nimport boto3.session\n", encoding="utf-8")

    assert _loose([probe]) == ["boto3"]


def test_the_check_finds_a_relative_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check itself, on a package of its own: a record that imports the
    state file is found, and the table forbids it."""
    (tmp_path / "records").mkdir()
    probe = tmp_path / "records" / "probe.py"
    probe.write_text("from ..store import Store\n", encoding="utf-8")
    monkeypatch.setattr(layers_helpers, "SOURCE", tmp_path)

    found = [module for module, _ in imports_of(probe)]

    assert found == ["benethos_mailbox_agents.store"]
    assert layer(found[0]) not in MAY_IMPORT["records"]


def _module(path: Path) -> str:
    """The module of ``path``, a package by its ``__init__``."""
    parts = path.relative_to(SOURCE).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join([PACKAGE, *parts])


def _graph() -> dict[str, set[str]]:
    """Which module of the package imports which, the modules as nodes."""
    nodes = {_module(path): path for path in modules()}
    graph: dict[str, set[str]] = {name: set() for name in nodes}
    for name, path in nodes.items():
        for target, _ in imports_of(path):
            while target and target not in nodes:
                target = target.rpartition(".")[0]
            if target and target != name:
                graph[name].add(target)
    return graph


def _down_to(node: str, stack: list[str], on_stack: set[str]) -> list[str]:
    """Take the nodes off ``stack`` down to ``node``: one strongly
    connected part."""
    part = []
    while True:
        taken = stack.pop()
        on_stack.discard(taken)
        part.append(taken)
        if taken == node:
            return part


def _circles(graph: dict[str, set[str]]) -> list[list[str]]:
    """The strongly connected parts of ``graph`` of more than one node,
    by Tarjan's algorithm."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        for target in graph[node]:
            if target not in index:
                visit(target)
                low[node] = min(low[node], low[target])
            elif target in on_stack:
                low[node] = min(low[node], index[target])
        if low[node] == index[node]:
            part = _down_to(node, stack, on_stack)
            if len(part) > 1:
                found.append(sorted(part))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return found


def test_no_import_closes_a_circle() -> None:
    graph = _graph()

    assert len(graph) > 50
    assert _circles(graph) == []


def test_a_circle_is_found() -> None:
    assert _circles({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}) == [
        ["a", "b", "c"]
    ]
