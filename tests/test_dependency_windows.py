"""The patch windows of the three programs: every runtime dependency of
the service, the MCP server and the agents is ``~=x.y.z`` at the version
tested last, a patch arrives by itself and a minor with a release. The
libraries keep their floors."""

from __future__ import annotations

import re
import tomllib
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
