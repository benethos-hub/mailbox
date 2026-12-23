"""The patch windows of the three programs: every runtime dependency of
the service, the MCP server and the agents is ``~=x.y.z`` at the version
tested last, a patch arrives by itself and a minor with a release. The
libraries keep their floors, and the build backend and uv are one version
each."""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from importlib.metadata import packages_distributions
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
    name_of,
    needs_of,
    project_of,
)
from .repository_helpers import workflow_files

PROGRAMS = [SERVICE, MCP, AGENTS]
WINDOW = r"[A-Za-z0-9_.-]+(\[[^\]]*\])?~=\d+\.\d+\.\d+"

# A floor without a window, each with its reason.
EXCEPTIONS: dict[Path, dict[str, str]] = {
    MCP: {
        "uvicorn": "mcp brings it and decides its version",
        "starlette": "mcp brings it and decides its version",
        "anyio": "mcp brings it and decides its version",
        "typing-extensions": "pydantic brings it and decides its version",
    },
    SERVICE: {
        "opentelemetry-api": "fastapi brings it, nothing here imports it",
        "publicsuffixlist": "data",
    },
    AGENTS: {},
}

# A version of two parts: ``~=x.y`` holds the major line, the nearest
# form its version scheme allows. ``~=x.y.0`` would be an exact pin.
TWO_PARTS = {"idna": r"idna~=\d+\.\d+"}


def _needs(package: Path) -> list[str]:
    """The runtime dependencies of ``package``, its extras included."""
    extras = project_of(package).get("optional-dependencies", {})
    return needs_of(package) + [need for needs in extras.values() for need in needs]


def _workspace() -> set[str]:
    return {str(project_of(package)["name"]) for package in PACKAGES}


@pytest.mark.parametrize("package", PROGRAMS, ids=lambda p: p.name)
def test_every_runtime_dependency_stays_inside_a_patch_window(package: Path) -> None:
    """A window, a pin of the workspace, an exception or a version of two
    parts, nothing else."""
    loose = []
    for need in _needs(package):
        name = name_of(need)
        if name in _workspace() or name in EXCEPTIONS[package]:
            continue
        pattern = TWO_PARTS.get(name, WINDOW)
        if not re.fullmatch(pattern, need):
            loose.append(need)
    assert not loose, f"{package.name}: no patch window: {loose}"


@pytest.mark.parametrize("package", PROGRAMS, ids=lambda p: p.name)
def test_an_exception_still_holds_a_floor(package: Path) -> None:
    """An exception the program no longer names, or names in a window,
    leaves the list, so it cannot rot."""
    floors = {name_of(need) for need in _needs(package) if ">=" in need}
    assert set(EXCEPTIONS[package]) <= floors


def test_a_package_has_one_window_in_every_program() -> None:
    windows: dict[str, set[str]] = {}
    for package in PROGRAMS:
        for need in _needs(package):
            if "~=" in need:
                windows.setdefault(name_of(need), set()).add(need.split("~=")[1])
    assert {name: found for name, found in windows.items() if len(found) > 1} == {}


@pytest.mark.parametrize("package", [CLIENT, COMMON], ids=lambda p: p.name)
def test_a_library_keeps_its_floors(package: Path) -> None:
    assert [need for need in _needs(package) if "~=" in need] == []


def test_the_sdk_in_development_shares_the_window_of_the_runtime() -> None:
    root = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    [development] = [n for n in root["dependency-groups"]["dev"] if name_of(n) == "mcp"]
    [runtime] = [n for n in needs_of(MCP) if name_of(n) == "mcp"]
    assert development.split("~=")[1] == runtime.split("~=")[1]
    assert development.startswith("mcp[cli]~=")


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _imported(package: Path) -> dict[str, str]:
    """The top-level modules the code under ``src/`` of ``package``
    imports at the top of a module, beyond the standard library, each
    with a file that imports it."""
    found: dict[str, str] = {}
    for path in sorted((package / "src").rglob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                modules = [node.module or ""]
            else:
                continue
            for module in modules:
                top = module.split(".")[0]
                if top and top != "__future__" and top not in sys.stdlib_module_names:
                    found.setdefault(top, path.relative_to(package).as_posix())
    return found


@pytest.mark.parametrize("package", PROGRAMS, ids=lambda p: p.name)
def test_a_program_names_every_package_it_imports(package: Path) -> None:
    """A module imported at the top of a module comes from a package the
    program names, so its window holds what runs, not that of another
    package that brings it."""
    named = {_normal(name_of(need)) for need in _needs(package)}
    named.add(_normal(str(project_of(package)["name"])))
    distributions = packages_distributions()
    unnamed = {
        module: where
        for module, where in _imported(package).items()
        if not {_normal(d) for d in distributions.get(module, [module])} & named
    }
    assert unnamed == {}


def _dependabot_uv() -> str:
    """The block of uv in dependabot.yml, as far as the next ecosystem."""
    text = (ROOT / ".github" / "dependabot.yml").read_text("utf-8")
    return text.split('package-ecosystem: "uv"', 1)[1].split("package-ecosystem", 1)[0]


def _names(after: str) -> set[str]:
    """The names of the list that follows ``after`` in the block of uv."""
    found = re.search(after + r"\s*\[(.*?)\]", _dependabot_uv(), re.S)
    assert found, after
    return set(re.findall(r'"([^"]+)"', found[1]))


def _windowed() -> set[str]:
    return {
        name_of(need)
        for package in PROGRAMS
        for need in _needs(package)
        if "~=" in need
    }


def test_dependabot_keeps_the_patch_windows() -> None:
    """Left to itself it widens a window to a range over two minors."""
    assert 'versioning-strategy: "increase-if-necessary"' in _dependabot_uv()


def test_dependabot_proposes_each_windowed_package_alone() -> None:
    """The windowed packages are exactly the ones the first group leaves
    out, and those of the group of patches but mcp, which comes alone
    whatever the bump. A new window without its line here fails."""
    windowed = _windowed()
    assert "mcp" in windowed
    assert _names(r"exclude-patterns:") == windowed
    assert _names(r"window-patches:\s*patterns:") | {"mcp"} == windowed
    assert "mcp" not in _names(r"window-patches:\s*patterns:")
    assert re.search(
        r"window-patches:\s*patterns:\s*\[.*?\]\s*update-types: \[\"patch\"\]",
        _dependabot_uv(),
        re.S,
    )


def test_every_package_builds_with_one_exact_backend() -> None:
    """uv.lock holds no build backend, so an image and a wheel of a
    release would take the newest of that day. The package of the live
    checks builds with the same."""
    needs = {
        folder.name: tomllib.loads((folder / "pyproject.toml").read_text("utf-8"))[
            "build-system"
        ]["requires"]
        for folder in (*PACKAGES, ROOT / "live")
    }
    (backend,) = needs["live"]
    assert re.fullmatch(r"hatchling==\d+\.\d+\.\d+", backend)
    assert all(need == [backend] for need in needs.values()), needs


def test_the_workflows_and_the_images_take_one_uv() -> None:
    """Without a version setup-uv takes the newest of the day, which then
    makes the lock of the Claude Desktop bundle in a release. Dependabot
    raises the image of the Dockerfiles, not the input of the action, so
    this fails until the workflows follow."""
    images = {
        path.parent.name: re.findall(
            r"^FROM ghcr\.io/astral-sh/uv:([\d.]+)@", path.read_text("utf-8"), re.M
        )
        for path in (ROOT / "containers" / "images").glob("*/Dockerfile")
    }
    [version] = {found for versions in images.values() for found in versions}
    assert all(images.values()), images
    steps = [
        step
        for path in workflow_files()
        for step in path.read_text("utf-8").split("uses: astral-sh/setup-uv@")[1:]
    ]
    assert len(steps) >= 4
    for step in steps:
        given = re.match(r'.*\n\s+with:\n\s+version: "([\d.]+)"\n', step)
        assert given and given[1] == version, step[:120]


# The READMEs that say the windows hold, and the programs whose
# exceptions each of them names.
WINDOW_READMES = {
    ROOT / "README.md": PROGRAMS,
    MCP / "README.md": [MCP],
    SERVICE / "README.md": [SERVICE],
    AGENTS / "README.md": [AGENTS],
}


@pytest.mark.parametrize("readme", WINDOW_READMES, ids=lambda p: p.parent.name)
def test_a_readme_on_the_windows_names_their_exceptions(readme: Path) -> None:
    """A README that says a new minor arrives with a release names the
    dependencies kept at a floor, whose new minor arrives by itself."""
    text = " ".join(readme.read_text(encoding="utf-8").split())
    assert "patch windows" in text
    for package in WINDOW_READMES[readme]:
        for name in EXCEPTIONS[package]:
            assert name in text, (readme.parent.name, name)
