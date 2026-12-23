"""The code itself, checked: where it logs, what a handler of any failure
does, how large a module and a class may grow, and that a helper of
``common/`` exists once. The layering is ``test_architecture``'s.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from .source_helpers import HELPERS, PACKAGE, REPOSITORY, ROOT, modules, own_part

# The calls that write a line at INFO or above (docs/mailbox-service/LOGGING.md rule
# 6.2).
LOUD = {"info", "warning", "error", "exception", "critical"}
LOGGERS = {"log", "logger", "logging"}


def _loud_calls(path: Path) -> list[int]:
    """The lines where the file logs at INFO or above: ``log.info(...)``,
    ``logging.warning(...)``, ``logging.getLogger(...).error(...)``."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in LOUD:
            continue
        target = node.func.value
        if (isinstance(target, ast.Name) and target.id in LOGGERS) or (
            isinstance(target, ast.Call)
            and isinstance(target.func, ast.Attribute)
            and target.func.attr == "getLogger"
        ):
            found.append(node.lineno)
    return found


def test_the_data_layer_logs_nothing_above_debug() -> None:
    """It decides nothing and knows neither actor nor reason: what it
    notices goes up as a result or an error, and the domain logs it."""
    loud = [
        f"{name}:{line}"
        for name, path in modules()
        if own_part(name) == "data"
        for line in _loud_calls(path)
    ]
    assert loud == []


# Where the JSON of a server is read (docs/mailbox-service/architecture/
# rules.md rule 9): a model of an answer derives from ``wire.Shape``, which
# passes added fields by and counts a null as left out.
SERVERS = tuple(
    f"{PACKAGE}.data.{part}." for part in ("connect", "providers", "protocols")
)


def test_an_answer_of_a_server_is_read_as_a_shape() -> None:
    """No model there derives from ``BaseModel`` itself, but ``Shape``
    in ``wire.py``. A list or a map at the root is a ``RootModel``."""
    own = [
        f"{name}:{node.lineno} {node.name}"
        for name, path in modules()
        if name.startswith(SERVERS) and name != f"{PACKAGE}.data.protocols.wire"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ClassDef)
        and any(
            (isinstance(base, ast.Name) and base.id == "BaseModel")
            or (isinstance(base, ast.Attribute) and base.attr == "BaseModel")
            for base in node.bases
        )
    ]
    assert own == []


def _gets_a_logger(path: Path) -> list[int]:
    """The lines where the file calls ``getLogger``."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Attribute) and node.func.attr == "getLogger")
            or (isinstance(node.func, ast.Name) and node.func.id == "getLogger")
        )
    ]


def test_the_domain_logs_through_activities() -> None:
    """A domain service hands an activity to ``ActivityLog.record``. No
    module of the domain but the activities has a logger (rule 6.1)."""
    activity = f"{PACKAGE}.domain.activity"
    found = [
        f"{name}:{line}"
        for name, path in modules()
        if own_part(name) == "domain"
        and name != activity
        and not name.startswith(activity + ".")
        for line in _gets_a_logger(path) + _loud_calls(path)
    ]
    assert found == []


# What a handler of any failure may do instead of raising: record it as an
# activity, or hand it to the logging module's own error handling.
RECORDERS = {"record", "_record", "_failed", "handleError"}
BROAD = {"Exception", "BaseException"}


def _broad_handlers(path: Path) -> list[ast.ExceptHandler]:
    """The handlers of ``except Exception`` and ``except BaseException``."""
    return [
        node
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ExceptHandler)
        and (
            node.type is None
            or (isinstance(node.type, ast.Name) and node.type.id in BROAD)
        )
    ]


def _raises(handler: ast.ExceptHandler) -> bool:
    return any(isinstance(n, ast.Raise) for n in ast.walk(handler))


def _records(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(handler):
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else None
            if name in RECORDERS:
                return True
    return False


def test_a_broad_handler_raises_or_records() -> None:
    """A handler of any failure raises on, or records what it swallows.
    One of BaseException always raises, so a cancellation goes through."""
    silent = []
    for name, path in modules():
        for handler in _broad_handlers(path):
            catches_all = handler.type is None or (
                isinstance(handler.type, ast.Name)
                and handler.type.id == "BaseException"
            )
            if _raises(handler) or (not catches_all and _records(handler)):
                continue
            silent.append(f"{name}:{handler.lineno}")
    assert silent == []


# Hard limits (docs/mailbox-service/ARCHITECTURE.md 15): what grows beyond them is split
# by subject.
MAX_LINES = 500
MAX_METHODS = 30
# Where the limits hold: the package and its tests. The tests at the
# repository's root hold them for those and for the live checks.
SIZED = (ROOT, Path(__file__).resolve().parent)


def test_modules_and_classes_stay_small() -> None:
    violations = []
    for path in sorted(p for folder in SIZED for p in folder.rglob("*.py")):
        text = path.read_text("utf-8")
        name = path.relative_to(REPOSITORY).as_posix()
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


# The copies the shared helpers replaced (docs/mailbox-service/ARCHITECTURE.md 2), and
# the one module that holds each now. None may come back elsewhere, under
# its name or with a leading underscore. A helper of mailbox-common, such
# as plural, is held once by that package's own test.
REPLACED_COPIES = {
    "one_line": HELPERS,
    "loopback": HELPERS,
    "host_of": HELPERS,
    "day": HELPERS,
    "before": HELPERS,
    "user_names": "web/pages/filters.py",
    "filter": "web/pages/filters.py",
}


def _functions(path: Path) -> set[str]:
    """The functions a module defines at its top level, without a leading
    underscore."""
    tree = ast.parse(path.read_text("utf-8"))
    return {
        node.name.lstrip("_")
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }


def test_a_helper_of_common_exists_once() -> None:
    helpers = ROOT / HELPERS
    shared = set().union(*(_functions(p) for p in helpers.rglob("*.py")))
    violations = []
    for path in sorted(ROOT.rglob("*.py")):
        if path.is_relative_to(helpers):
            continue
        name = path.relative_to(ROOT).as_posix()
        replaced = {f for f, home in REPLACED_COPIES.items() if home != name}
        for function in sorted(_functions(path) & (shared | replaced)):
            violations.append(f"{name}: {function}")
    assert not violations, "a copy of a helper:\n  " + "\n  ".join(violations)


def test_templates_ask_operations_not_providers() -> None:
    """A template asks ``can``, what the page was handed: never a
    capability, and it compares no kind of account. Setting up an account
    draws its form from the kind's description (U6). Showing the kind is
    no question."""
    from benethos_mailbox_service.data.models import ProviderType

    kinds = "|".join(re.escape(p.value) for p in ProviderType)
    named = re.compile(r"capabilit|[\"'](?:" + kinds + r")[\"']", re.IGNORECASE)
    templates = ROOT / "web" / "pages" / "templates"
    assert len(list(templates.rglob("*.html"))) > 20
    violations = [
        f"{path.relative_to(templates).as_posix()}: {found.group(0)}"
        for path in sorted(templates.rglob("*.html"))
        for found in named.finditer(path.read_text(encoding="utf-8"))
    ]
    assert not violations, "a template names a provider:\n  " + "\n  ".join(violations)


def test_htmx_is_spoken_in_one_module() -> None:
    """The headers htmx sends and follows are read and written in
    ``web/pages/templates.py`` alone, so another version of htmx touches
    one module of Python."""
    home = ROOT / "web" / "pages" / "templates.py"
    spoken = re.compile(r"HX-(?:Request|Redirect)")
    violations = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(ROOT.rglob("*.py"))
        if path != home and spoken.search(path.read_text("utf-8"))
    ]
    assert not violations, "htmx outside templates.py:\n  " + "\n  ".join(violations)


# What the rule below found when it came, left for a change of its own
# (2026-10-29): the OAuth clients as assembly builds them, and a host's
# first admin through the command line.
WHOLE_SERVICE = {
    "data/providers/test_gmail_changes.py",
    "data/storage/test_sqlite_database.py",
}


def test_tests_of_the_data_layer_go_through_no_api() -> None:
    """A test sits in the folder of the code it tests (ARCHITECTURE 13).
    One that goes through the API or builds the whole service tests the
    domain or several layers, not the data layer."""
    tests = Path(__file__).resolve().parent
    violations = []
    excused = set()
    for path in sorted((tests / "data").rglob("test_*.py")):
        name = path.relative_to(tests).as_posix()
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and not node.level:
                named = [node.module or ""]
            elif isinstance(node, ast.Import):
                named = [alias.name for alias in node.names]
            else:
                continue
            for module in named:
                outside = module.split(".")[0] == "fastapi" or module.startswith(
                    "benethos_mailbox_service.assembly"
                )
                if outside and name in WHOLE_SERVICE:
                    excused.add(name)
                elif outside:
                    violations.append(f"{name}:{node.lineno} {module}")
    assert not violations, "a data test beyond its layer:\n  " + "\n  ".join(violations)
    stale = sorted(WHOLE_SERVICE - excused)
    assert not stale, f"remove from WHOLE_SERVICE: {stale}"


def test_no_test_of_the_service_reads_the_assets() -> None:
    """The scripts of ``assets/`` belong to the repository, and so do their
    tests (``tests/test_assets.py``): a test here reads what the service
    ships, not the repository around it."""
    tests = Path(__file__).resolve().parent
    reading = re.compile(r"""["']assets["']|["']assets/""")
    found = [
        path.relative_to(tests).as_posix()
        for path in sorted(tests.rglob("*.py"))
        if reading.search(path.read_text("utf-8"))
    ]
    assert found == [], "a test of the service reads assets/: " + ", ".join(found)


def test_no_test_of_the_domain_calls_an_adapter_itself() -> None:
    """A test sits in the folder of the code it tests (ARCHITECTURE 13):
    one that builds an adapter on a fake, through a ``*_adapter`` helper
    or ``provider_helpers``, tests the data layer and goes under
    ``tests/data/``."""
    tests = Path(__file__).resolve().parent
    found = []
    for path in sorted((tests / "domain").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                module = (node.module or "").rsplit(".", 1)[-1]
                if module.endswith("_adapter") or module == "provider_helpers":
                    name = path.relative_to(tests).as_posix()
                    found.append(f"{name}:{node.lineno} {module}")
    assert not found, "a domain test calls an adapter:\n  " + "\n  ".join(found)


# The tests of the storage take their repositories from one place
# (repositories_on, open_repositories, the fixture repositories), so a
# class of the database can be replaced without touching a test.
TESTS = Path(__file__).resolve().parent


# Where a database keeps its engine and the connection of its driver:
# a test reaches them through schema_helpers.py alone.
BENEATH = {"_place", "_driver", "_engine", "driver_connection"}


def test_only_the_schema_helpers_reach_beneath_a_database() -> None:
    found = [
        f"{path.relative_to(TESTS).as_posix()}:{node.lineno} {node.attr}"
        for path in sorted(TESTS.rglob("*.py"))
        if path.name != "schema_helpers.py"
        for node in ast.walk(ast.parse(path.read_text("utf-8")))
        if isinstance(node, ast.Attribute) and node.attr in BENEATH
    ]
    assert found == [], "a test reaches beneath a database:\n  " + "\n  ".join(found)


def test_no_test_imports_a_class_of_the_database() -> None:
    found = []
    for path in sorted(TESTS.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom):
                found += [
                    f"{path.relative_to(TESTS).as_posix()}: {alias.name}"
                    for alias in node.names
                    if alias.name.startswith("Sql")
                ]
    assert found == [], "a test imports a class of the database:\n  " + "\n  ".join(
        found
    )


# The service names no database under data/storage/sql/: how SQL differs
# between them is the storage group of mailbox-common.
DIALECTS = {"sqlite", "postgresql"}
# What only reaching a database server names: its functions, its codes
# of failure, its TLS and the connection of its driver.
SERVER_WORDS = re.compile(r"\bpg_\w+|\bsqlstate\b|\bsslmode\b|\bdriver_connection\b")
# The service reaches no server: that is the storage group of
# mailbox-common as well.


def test_only_the_dialect_module_names_a_database() -> None:
    sql = ROOT / "data" / "storage" / "sql"
    found = []
    for path in sorted(sql.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            named = (
                (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and node.value in DIALECTS
                )
                or (
                    isinstance(node, ast.ImportFrom)
                    and (node.module or "").startswith("sqlalchemy.dialects")
                )
                or (
                    isinstance(node, ast.Import)
                    and any(
                        a.name.startswith("sqlalchemy.dialects") for a in node.names
                    )
                )
            )
            if named:
                found.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    assert found == [], "a database named in the service's storage:\n  " + "\n  ".join(
        found
    )


def test_only_the_place_of_a_server_reaches_it() -> None:
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            text = (
                node.value
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
                else node.attr
                if isinstance(node, ast.Attribute)
                else node.id
                if isinstance(node, ast.Name)
                else None
            )
            if text is not None and SERVER_WORDS.search(text):
                found.append(f"{name}:{node.lineno}")
    assert found == [], "a server reached by the service:\n  " + "\n  ".join(found)


# Where SQL stands as text: the file of the database and the old chain
# of migrations in sqlite/. Every other statement is an expression of
# SQLAlchemy, so none is built from the text of a mail or of a caller.
SQL_AS_TEXT_HOMES = ("data/storage/sqlite/",)
SQL_STATEMENT = re.compile(
    r"\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|PRAGMA)\s"
)


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(
            node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        ):
            body = node.body
            if body and isinstance(body[0], ast.Expr):
                found.add(id(body[0].value))
    return found


def _speaks_sql(node: ast.AST, docstrings: set[int]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return id(node) not in docstrings and bool(SQL_STATEMENT.match(node.value))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        called = node.func
        if called.attr == "exec_driver_sql":
            return True
        return (
            called.attr == "text"
            and isinstance(called.value, ast.Name)
            and called.value.id in {"sa", "sqlalchemy"}
        )
    if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
        "sqlalchemy"
    ):
        return any(alias.name == "text" for alias in node.names)
    return False


def test_sql_stands_as_text_only_beside_the_database_file() -> None:
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        place = path.relative_to(ROOT).as_posix()
        if place.startswith(SQL_AS_TEXT_HOMES):
            continue
        tree = ast.parse(path.read_text("utf-8"))
        docstrings = _docstrings(tree)
        found += [
            f"{place}:{node.lineno}"
            for node in ast.walk(tree)
            if _speaks_sql(node, docstrings)
        ]
    assert found == [], "SQL as text outside its homes:\n  " + "\n  ".join(found)


def test_nobody_reads_the_words_of_a_refusal() -> None:
    """The field a refusal belongs to, and the code a server named, are
    told where it is raised. Read from its message, the word a person
    typed or a library's wording decides it."""
    found = []
    read = re.compile(
        r"exc\.message\.(upper|lower|startswith|endswith|find|index|count)\(|"
        r"\.(search|match|fullmatch|finditer|findall)\([^()]*\bexc\.message\b"
    )
    for home in ("web/pages", "domain", "data/providers"):
        for path in sorted((ROOT / home).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                words = ast.unparse(node) if isinstance(node, ast.expr) else ""
                compared = isinstance(node, ast.Compare) and "exc.message" in words
                if compared or read.search(words):
                    found.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    assert not found, "a refusal judged by its words:\n  " + "\n  ".join(found)
