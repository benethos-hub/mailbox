"""What the five distributions ship beside their code.

Each package carries a copy of the repository's LICENSE, since a wheel can
only include files from its own folder, and all five are released
together under one version. The documentation quotes that version in several
places, and those examples must follow it.
"""

from __future__ import annotations

import importlib
import json
import re
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

from .publish_helpers import (
    AGENTS,
    CLIENT,
    COMMON,
    MCP,
    PACKAGES,
    ROOT,
    SERVICE,
    module_of,
    name_of,
    needs_of,
    project_of,
)
from .repository_helpers import REPOSITORY, read, repository_files


def _version() -> str:
    return str(project_of(PACKAGES[0])["version"])


def _numbers(version: str) -> tuple[int, ...]:
    """A version of plain numbers, comparable as numbers."""
    return tuple(int(part) for part in version.split("."))


def test_every_package_of_the_workspace_is_checked() -> None:
    """A package added under packages/ is in every test here."""
    found = {
        path
        for path in (ROOT / "packages").iterdir()
        if (path / "pyproject.toml").is_file()
    }
    assert found == set(PACKAGES)


@pytest.mark.parametrize("package", PACKAGES, ids=lambda p: p.name)
def test_the_license_is_the_repositorys(package: Path) -> None:
    assert (package / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert project_of(package)["license-files"] == ["LICENSE"]


def test_the_packages_share_one_version() -> None:
    versions = {project_of(package)["version"] for package in PACKAGES}
    assert len(versions) == 1, versions


@pytest.mark.parametrize(
    ("package", "needed"),
    [(MCP, CLIENT), (MCP, COMMON), (SERVICE, COMMON), (AGENTS, COMMON)],
    ids=["mcp-client", "mcp-common", "service-common", "agents-common"],
)
def test_a_package_needs_another_of_its_own_version(
    package: Path, needed: Path
) -> None:
    """They are released together. A package of the workspace pins
    another to the version beside it, so an install never mixes two
    releases. The pin may name extras: ``name[paths]==X.Y.Z``."""
    pin = rf"{re.escape(str(project_of(needed)['name']))}(\[[\w,]+\])?=={_version()}"
    assert any(re.fullmatch(pin, need) for need in needs_of(package))


def test_the_programs_bring_the_driver_of_postgresql() -> None:
    """The service and the agents bring the driver with their extra
    ``postgres``, as a window not below the minimum of the common
    package's, their images install it, the job lowest-agents audits it,
    and the job postgres runs the suites of the three against the
    server."""
    [driver] = project_of(COMMON)["optional-dependencies"]["postgres"]
    name, floor = driver.split(">=")
    ci = _ci()
    job = re.search(r"^  postgres:\n(.*?)(?=^  [\w-]+:\n|^  # )", ci, re.M | re.S)
    assert job is not None
    for package in (SERVICE, AGENTS, COMMON):
        assert f"{package.relative_to(ROOT).as_posix()}/tests" in job[1]
    for package in (SERVICE, AGENTS):
        [brought] = project_of(package)["optional-dependencies"]["postgres"]
        brings, window = brought.split("~=")
        assert brings == name
        assert _numbers(window) >= _numbers(floor)
        image = ROOT / "containers/images" / package.name / "Dockerfile"
        assert "--extra postgres" in image.read_text("utf-8")
    assert "packages/mailbox-agents[postgres]" in ci


def test_a_pin_inside_the_workspace_is_exact() -> None:
    """Every dependency on another package of the workspace names its
    version with ``==``."""
    names = {str(project_of(p)["name"]) for p in PACKAGES}
    loose = [
        f"{package.name}: {need}"
        for package in PACKAGES
        for need in needs_of(package)
        if name_of(need) in names and f"=={_version()}" not in need
    ]
    assert not loose


@pytest.mark.parametrize("package", PACKAGES, ids=lambda p: p.name)
def test_the_installed_version_is_the_projects(package: Path) -> None:
    """After a version bump without ``uv sync``, the code still reports
    the old version in /v1/health, the OpenAPI document and ``--version``."""
    project = project_of(package)
    assert version(str(project["name"])) == project["version"]


@pytest.mark.parametrize("package", PACKAGES, ids=lambda p: p.name)
def test_the_module_reports_the_projects_version(package: Path) -> None:
    """``__version__``, which ``--version`` and a caller of the client
    read."""
    module = importlib.import_module(module_of(package))
    assert module.__version__ == project_of(package)["version"]


@pytest.mark.parametrize("package", PACKAGES, ids=lambda p: p.name)
def test_the_type_marker_ships_empty(package: Path) -> None:
    """Without ``py.typed`` a type checker treats the installed package as
    untyped (PEP 561). The file is a marker and has no content."""
    marker = package / "src" / module_of(package) / "py.typed"
    assert marker.is_file(), f"{marker} is missing"
    assert marker.read_bytes() == b""


# Classifiers every package carries alike. The others, such as a
# framework or a topic, are the package's own.
SHARED_CLASSIFIERS = (
    "Development Status",
    "Intended Audience",
    "Operating System",
    "Programming Language",
    "Typing",
)


def test_the_packages_describe_themselves_alike() -> None:
    """The same Python versions, author, audience and links, so that PyPI
    shows the five as one release. Each points to its own README, as its
    homepage and as its documentation. The status is each package's own
    (test_the_status_follows_the_classifier)."""
    projects = [project_of(package) for package in PACKAGES]
    for key in ("requires-python", "authors"):
        values = {json.dumps(project[key]) for project in projects}
        assert len(values) == 1, f"{key} differs: {sorted(values)}"
    shared = set()
    for project in projects:
        classifiers = project["classifiers"]
        assert isinstance(classifiers, list)
        shared.add(
            tuple(
                c
                for c in classifiers
                if c.startswith(SHARED_CLASSIFIERS)
                and not c.startswith("Development Status ::")
            )
        )
    assert len(shared) == 1, f"the classifiers differ: {sorted(shared)}"
    links = set()
    for package, project in zip(PACKAGES, projects, strict=True):
        urls = project["urls"]
        assert isinstance(urls, dict)
        home = f"/tree/main/packages/{package.name}#readme"
        homepage = str(urls.pop("Homepage"))
        assert homepage.endswith(home)
        assert urls.pop("Documentation") == homepage
        links.add(json.dumps(urls, sort_keys=True))
        assert (package / str(project["readme"])).is_file()
    assert len(links) == 1, f"the links differ: {sorted(links)}"


def _minor(name: str) -> tuple[int, int]:
    major, minor = name.split(".")
    return int(major), int(minor)


def _ci() -> str:
    return read("ci.yml")


def _tested() -> list[str]:
    """The Python versions the job test of ci.yml names, lowest first."""
    versions = re.findall(r"^ +python-versions: '\[(.*)\]'$", _ci(), re.M)
    assert len(versions) == 1, versions
    return sorted((v.strip(' "') for v in versions[0].split(",")), key=_minor)


# A new Python version goes into the matrix, the classifiers, the coverage
# run, fresh-install and the documentation at once. The tests below
# fail for each of them that is left behind.


def test_the_classifiers_name_the_tested_versions() -> None:
    """The five name the same, as test_the_packages_describe_themselves_alike
    checks, so the service stands for all."""
    classifiers = project_of(SERVICE)["classifiers"]
    assert isinstance(classifiers, list)
    named = [
        found.group(1)
        for c in classifiers
        if (found := re.fullmatch(r"Programming Language :: Python :: (3\.\d+)", c))
    ]
    assert sorted(named, key=_minor) == _tested()


def test_the_lowest_tested_version_is_the_floor() -> None:
    """requires-python allows the lowest tested version, and each
    lowest-* job installs on it."""
    lowest = _tested()[0]
    assert project_of(SERVICE)["requires-python"] == f">={lowest}"
    calls = re.findall(
        r"python-lowest-versions\.yml@main\n +with:\n +python-version: \"(\S+)\"$",
        _ci(),
        re.M,
    )
    assert len(calls) == _ci().count("python-lowest-versions.yml@main")
    assert set(calls) == {lowest}


def test_the_newest_tested_version_measures_and_installs() -> None:
    """The coverage is measured on the newest version, and the jobs that
    pick a Python of their own, fresh-install, browser and postgres, run
    on it."""
    newest = _tested()[-1]
    measured = re.findall(r'^ +coverage-python: "(\S+)"$', _ci(), re.M)
    assert measured == [newest]
    installed = re.findall(r'^ +UV_PYTHON: "(\S+)"$', _ci(), re.M)
    assert len(installed) == 3 and set(installed) == {newest}


@pytest.mark.parametrize(
    ("relative", "pattern"),
    [
        ("CLAUDE.md", r"Python (3\.\d+)-(3\.\d+)\."),
        ("docs/mailbox-service/CONCEPT.md", r"^\| Python \| (3\.\d+)–(3\.\d+) \|$"),
    ],
    ids=["CLAUDE.md", "CONCEPT.md"],
)
def test_the_documentation_names_the_tested_versions(
    relative: str, pattern: str
) -> None:
    tested = _tested()
    text = (ROOT / relative).read_text("utf-8")
    assert re.findall(pattern, text, re.M) == [(tested[0], tested[-1])]


# Every place the documentation names the current version, as a file and a
# pattern whose group is that version. The pattern must still match, or the
# test would pass while it checks nothing.
PATTERNS = {
    "status": r"version (\d+\.\d+\.\d+)\.",
    "tag": r"the version \(`(\d+\.\d+\.\d+)`\)",
    "image": r"ghcr\.io/benethos-hub/benethos-mailbox-(?:service|mcp):(\d+\.\d+\.\d+)",
    # The version the compose file of operation runs.
    "env": r"MAILBOX_VERSION=(\d+\.\d+\.\d+)",
    # The image tag of the minor line. It stays across a patch release and
    # moves with a minor one, so it is compared with the first two parts.
    "minor": r"the minor version\s+\(`(\d+\.\d+)`\)",
    # A JSON file that repeats the version, such as the MCP Registry entry.
    "json": r'"version": "(\d+\.\d+\.\d+)"',
    # The file name of the Claude Desktop bundle a release carries.
    "bundle": r"benethos-mailbox-mcp-(\d+\.\d+\.\d+)\.mcpb",
    # The tag in the address a README downloads the folder of operation
    # from, so the files fit the images of the release.
    "tag-address": (
        r"raw\.githubusercontent\.com/benethos-hub/mailbox/v(\d+\.\d+\.\d+)/"
    ),
}
VERSION_EXAMPLES = [
    ("README.md", "status"),
    ("containers/README.md", "status"),
    ("containers/production/mailbox-service/README.md", "status"),
    ("containers/production/mailbox-service-with-mcp-connector/README.md", "status"),
    ("containers/production/mailbox-service/.env.example", "env"),
    ("containers/production/mailbox-agents/.env.example", "env"),
    ("containers/live/mailbox-agents/README.md", "env"),
    ("containers/production/mailbox-service/README.md", "image"),
    ("containers/production/mailbox-service/README.md", "tag-address"),
    (
        "containers/production/mailbox-service-with-mcp-connector/README.md",
        "tag-address",
    ),
    ("packages/mailbox-service/README.md", "env"),
    ("docs/mailbox-service/CONCEPT.md", "status"),
    ("docs/ROADMAP.md", "status"),
    ("docs/mailbox-service/MICROSOFT.md", "status"),
    ("docs/mailbox-service/GOOGLE.md", "status"),
    ("docs/mailbox-service/CONNECT.md", "status"),
    ("packages/mailbox-service/README.md", "status"),
    ("packages/mailbox-service/README.md", "tag"),
    ("packages/mailbox-service/README.md", "image"),
    ("packages/mailbox-client/README.md", "status"),
    ("packages/mailbox-mcp/README.md", "status"),
    ("packages/mailbox-common/README.md", "status"),
    ("packages/mailbox-agents/README.md", "status"),
    ("packages/mailbox-mcp/README.md", "tag"),
    ("packages/mailbox-mcp/README.md", "image"),
    (".github/publish/mcp-registry/server.json", "json"),
    (".github/publish/mcp-registry/server.json", "bundle"),
    (".github/publish/mcpb/manifest.json", "json"),
    ("docs/mailbox-service/openapi.json", "json"),
]

MINOR_EXAMPLES = [
    ("packages/mailbox-service/README.md", "minor"),
    ("packages/mailbox-mcp/README.md", "minor"),
]


def _ids(examples: list[tuple[str, str]]) -> list[str]:
    return [f"{relative}:{kind}" for relative, kind in examples]


def _found(relative: str, kind: str) -> set[str]:
    text = (ROOT / relative).read_text("utf-8")
    found = set(re.findall(PATTERNS[kind], text))
    assert found, f"{relative} no longer contains {PATTERNS[kind]!r}"
    return found


@pytest.mark.parametrize(
    ("relative", "kind"), VERSION_EXAMPLES, ids=_ids(VERSION_EXAMPLES)
)
def test_version_examples_are_current(relative: str, kind: str) -> None:
    stale = _found(relative, kind) - {_version()}
    assert not stale, f"{relative} still shows {sorted(stale)}, not {_version()}"


@pytest.mark.parametrize(("relative", "kind"), MINOR_EXAMPLES, ids=_ids(MINOR_EXAMPLES))
def test_minor_line_examples_are_current(relative: str, kind: str) -> None:
    minor = ".".join(_version().split(".")[:2])
    stale = _found(relative, kind) - {minor}
    assert not stale, f"{relative} still shows {sorted(stale)}, not {minor}"


# --- every place, not only the listed ones ---------------------------------------

# Text files are searched whole for the patterns above. The changelog keeps
# the old versions on purpose, the lockfile is checked on its own.
SEARCHED = {".md", ".toml", ".yaml", ".yml", ".json", ".example", ".html", ".txt"}
SKIPPED_FILES = {"CHANGELOG.md", "uv.lock", "package-lock.json"}


def _text_files() -> list[Path]:
    return [
        path
        for path in repository_files()
        if path.name not in SKIPPED_FILES
        and (path.suffix in SEARCHED or path.name == "Dockerfile")
    ]


# The compose files of operation that name no version until a release
# that holds what they run sets it.
UNSET_UNTIL_RELEASE = (
    "containers/production/mailbox-service-with-mcp-connector/.env.example",
)


@pytest.mark.parametrize("relative", UNSET_UNTIL_RELEASE)
def test_a_version_left_empty_is_empty_or_the_current_one(relative: str) -> None:
    """MAILBOX_VERSION stands there, empty or the current version, never
    another. docs/RELEASING.md names the file, so a release sets it."""
    found = re.findall(
        r"^MAILBOX_VERSION=(.*)$", (ROOT / relative).read_text("utf-8"), re.M
    )
    assert found in ([""], [_version()]), found


def test_no_file_names_another_version() -> None:
    """A place that names the version anywhere in the repository, also
    one not in the lists above, names the current one."""
    current = _version()
    minor = ".".join(current.split(".")[:2])
    stale = []
    for path in _text_files():
        text = path.read_text("utf-8", errors="replace")
        for kind, pattern in PATTERNS.items():
            wanted = minor if kind == "minor" else current
            for value in set(re.findall(pattern, text)) - {wanted}:
                stale.append(f"{path.relative_to(ROOT)}: {kind} {value}")
    assert not stale, "not the current version:\n  " + "\n  ".join(sorted(stale))


def test_the_openapi_document_has_the_version() -> None:
    document = json.loads(
        (ROOT / "docs" / "mailbox-service" / "openapi.json").read_text("utf-8")
    )
    assert document["info"]["version"] == _version()


def test_the_lockfile_has_the_version_of_every_package() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))
    names = {str(project_of(package)["name"]) for package in PACKAGES}
    locked = {p["name"]: p["version"] for p in lock["package"] if p["name"] in names}
    assert locked == dict.fromkeys(names, _version())


def test_the_changelog_names_the_version_as_its_newest_release() -> None:
    text = (ROOT / "CHANGELOG.md").read_text("utf-8")
    current = _version()
    released = re.findall(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d\d-\d\d$", text, re.M)
    assert released, "CHANGELOG.md names no release"
    assert released[0] == current
    base = REPOSITORY
    assert f"[Unreleased]: {base}/compare/v{current}...HEAD" in text
    assert re.search(rf"^\[{re.escape(current)}\]: {base}/", text, re.M)


def _status(package: Path) -> str:
    """The word of a package's one ``Development Status`` classifier."""
    classifiers = project_of(package)["classifiers"]
    assert isinstance(classifiers, list)
    found = [
        c.rpartition(" - ")[2].lower()
        for c in classifiers
        if c.startswith("Development Status ::")
    ]
    assert len(found) == 1, found
    return found[0]


def test_the_status_follows_the_classifier() -> None:
    """The four packages of the service share one status, the agents have
    their own until they reach it. Its word, such as "beta", stands in
    every status line of the documentation: a file of the agents, with
    mailbox-agents in its path, names theirs, every other file the
    repository's, as SECURITY.md does."""
    statuses = {_status(package) for package in PACKAGES if package != AGENTS}
    assert len(statuses) == 1, statuses
    status = statuses.pop()
    wrong = []
    for relative, kind in VERSION_EXAMPLES:
        if kind != "status":
            continue
        wanted = _status(AGENTS) if "mailbox-agents" in relative else status
        text = (ROOT / relative).read_text("utf-8")
        words = re.findall(r"([\w-]+), version \d+\.\d+\.\d+\.", text)
        wrong += [f"{relative}: {w}" for w in words if w.lower() != wanted]
    assert not wrong, "not the package's status:\n  " + "\n  ".join(wrong)
    assert f"The project is {status}." in (ROOT / "SECURITY.md").read_text("utf-8")


def _badges(relative: str) -> set[str]:
    """The PyPI packages the badges of a README name, each with the
    package name as its label."""
    text = (ROOT / relative).read_text("utf-8")
    badges = re.findall(
        r"\[!\[PyPI (\S+)\]\(https://img\.shields\.io/pypi/v/(\S+)"
        r"\?label=PyPI%20(\S+)&logo=pypi&logoColor=white\)\]",
        text,
    )
    assert all(alt == name == label for alt, name, label in badges), badges
    return {name for _, name, _ in badges}


def test_the_badges_name_the_packages() -> None:
    """The repository README and each package README show a PyPI badge
    per package, labelled with the package name."""
    names = {str(project_of(package)["name"]) for package in PACKAGES}
    assert _badges("README.md") == names
    for package in PACKAGES:
        assert _badges(f"packages/{package.name}/README.md") == names


def test_the_lowest_jobs_take_the_test_tools_of_the_dev_group() -> None:
    """Each lowest-* job of ci.yml installs pytest and its plugins at the
    lower bound the dev group of the root names, so the two move
    together."""
    root = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    group = root["dependency-groups"]["dev"]
    bounds = dict(
        found.groups()
        for line in group
        if isinstance(line, str) and (found := re.fullmatch(r"([\w-]+)(>=\S+)", line))
    )
    ci = read("ci.yml")
    jobs = re.findall(r"^  (lowest-[\w-]+):\n(.*?)(?=^  \S|\Z)", ci, re.M | re.S)
    assert len(jobs) >= 7, [name for name, _ in jobs]
    for name, body in jobs:
        block = re.search(r"requirements: \|\n((?:\s{8}\S.*\n)+)", body)
        assert block, f"{name} names no requirements"
        for line in block.group(1).split():
            pinned = re.fullmatch(r"([\w-]+)(>=\S+)", line)
            assert pinned, f"{name}: {line} names no lower bound"
            tool, bound = pinned.groups()
            assert bounds.get(tool) == bound, (
                f"{name}: {line}, dev has {bounds.get(tool)}"
            )
