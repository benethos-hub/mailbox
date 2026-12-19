"""What the tests of the demos read from a folder of containers/demo:
the ports a compose file publishes, the ports of every other folder, the
sections of a compose file, and the scripts mounted into the container
tools with the modules they import."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from .repository_helpers import ROOT

CONTAINERS = ROOT / "containers"
# A published port of a compose file: an address or none, then the host
# port, given or with a default, then the port of the container.
PORT = re.compile(r'"(?:[0-9.]+:)?(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+(?:/\w+)?"')
SETTING = re.compile(r"^([A-Z_]+)=(\d+)$", re.M)


def published(compose: str) -> list[str]:
    """The entries of every ports: list of a compose file."""
    blocks = re.findall(r"ports:\n((?:[ \t]+- .+\n)+)", compose)
    return [
        entry.strip().removeprefix("- ").strip('"')
        for block in blocks
        for entry in block.splitlines()
    ]


def ports_elsewhere(folder: Path) -> dict[int, str]:
    """The host ports the compose files outside ``folder`` publish, with
    the file of each."""
    taken: dict[int, str] = {}
    for compose in sorted(CONTAINERS.rglob("compose*.yaml")):
        if folder in compose.parents:
            continue
        example = compose.parent / ".env.example"
        given = (
            dict(SETTING.findall(example.read_text("utf-8")))
            if example.is_file()
            else {}
        )
        for name, default, fixed in PORT.findall(compose.read_text("utf-8")):
            port = int(fixed or given.get(name, default))
            taken[port] = compose.relative_to(CONTAINERS).as_posix()
    return taken


def mounts(folder: Path) -> dict[str, str]:
    """The scripts mounted at /env, by module name, with their source."""
    compose = (folder / "compose.yaml").read_text("utf-8")
    return dict(
        (name, source)
        for source, name in re.findall(r"- (\S+\.py):/env/(\w+)\.py:ro", compose)
    )


def imports(folder: Path, path: str) -> set[str]:
    """The top-level modules a script imports."""
    tree = ast.parse((folder / path).read_text("utf-8"))
    return {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module
    }


def section(text: str, indent: int, key: str) -> list[str]:
    """The lines under ``key`` at ``indent`` spaces, up to the next key at
    that depth or above, comments and blank lines left out."""
    found: list[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if depth <= indent:
            inside = depth == indent and stripped == f"{key}:"
        elif inside:
            found.append(line)
    return found


def networks_of(compose: str, service: str) -> tuple[list[str], str]:
    """The networks a service joins, and the block of that service."""
    services = "\n".join(section(compose, 0, "services"))
    block = "\n".join(section(services, 2, service))
    joined = [
        line.strip().removeprefix("- ").removesuffix(":")
        for line in section(block, 4, "networks")
        if len(line) - len(line.lstrip()) == 6
    ]
    return joined, block


def internal(compose: str, network: str) -> bool:
    """Whether a network of the compose file has no way out."""
    networks = "\n".join(section(compose, 0, "networks"))
    return "internal: true" in [line.strip() for line in section(networks, 2, network)]
