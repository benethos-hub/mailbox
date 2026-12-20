"""What the root tests read from the compose files and setup scripts of
containers/: the sections of a file, its services, their environment and
networks, the ports it publishes, the ports of every other folder, and
the statements a setup script makes a role with. Without a YAML library,
by the indentation compose files here keep."""

from __future__ import annotations

import re
from pathlib import Path

from .repository_helpers import ROOT

CONTAINERS = ROOT / "containers"
# A published port of a compose file: an address or none, then the host
# port, given or with a default, then the port of the container.
PORT = re.compile(r'"(?:[0-9.]+:)?(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+(?:/\w+)?"')
# A setting of an .env.example that names a number.
SETTING = re.compile(r"^([A-Z_]+)=(\d+)$", re.M)
# What a setup script sets before it makes a role, so that the server
# logs none of its statements, also when one fails.
QUIET = [
    "SET LOCAL log_statement = 'none';",
    "SET LOCAL log_min_duration_statement = -1;",
    "SET LOCAL log_min_error_statement = 'panic';",
]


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


def entries(compose: str, key: str) -> dict[str, list[str]]:
    """The entries of a top-level mapping such as services or networks,
    each with its lines, by its name."""
    found: dict[str, list[str]] = {}
    name = ""
    for line in section(compose, 0, key):
        if len(line) - len(line.lstrip()) == 2:
            name = line.strip().removesuffix(":")
            found[name] = []
        elif name:
            found[name].append(line)
    return found


def services(compose: str) -> dict[str, list[str]]:
    """The lines of each service of a compose file, by its name."""
    return entries(compose, "services")


def block(compose: str, service: str) -> str:
    """The lines of one service."""
    return "\n".join(services(compose).get(service, []))


def environment(compose: str, service: str) -> dict[str, str]:
    """The settings a service names under environment:, a merged anchor
    left out, the values without their quotes."""
    found: dict[str, str] = {}
    for line in section(block(compose, service), 4, "environment"):
        key, _, value = line.strip().partition(":")
        if key != "<<":
            found[key] = value.strip().strip("'\"")
    return found


def networks_of(compose: str, service: str) -> tuple[list[str], str]:
    """The networks a service joins, as a list or as a mapping, and the
    block of that service."""
    lines = block(compose, service)
    joined = [
        line.strip().removeprefix("- ").removesuffix(":")
        for line in section(lines, 4, "networks")
        if len(line) - len(line.lstrip()) == 6
    ]
    return joined, lines


def joined(compose: str) -> dict[str, list[str]]:
    """The networks each service joins, by the service."""
    return {name: networks_of(compose, name)[0] for name in services(compose)}


def neighbours(compose: str, service: str) -> set[str]:
    """The other services that share a network with ``service``."""
    found = joined(compose)
    mine = set(found[service])
    return {
        name
        for name, networks in found.items()
        if name != service and mine & set(networks)
    }


def internal(compose: str, network: str) -> bool:
    """Whether a network of the compose file has no way out."""
    lines = entries(compose, "networks").get(network, [])
    return "internal: true" in [line.strip() for line in lines]


def published(compose: str) -> list[str]:
    """The entries of every ports: list of a compose file."""
    blocks = re.findall(r"ports:\n((?:[ \t]+- .+\n)+)", compose)
    return [
        entry.strip().removeprefix("- ").strip('"')
        for block in blocks
        for entry in block.splitlines()
    ]


def example_settings(folder: Path) -> dict[str, str]:
    """The numbers the .env.example of ``folder`` sets, by their name."""
    example = folder / ".env.example"
    if not example.is_file():
        return {}
    return dict(SETTING.findall(example.read_text("utf-8")))


def ports_elsewhere(folder: Path) -> dict[int, str]:
    """The host ports the compose files outside ``folder`` publish, with
    the file of each."""
    taken: dict[int, str] = {}
    for compose in sorted(CONTAINERS.rglob("compose*.yaml")):
        if folder in compose.parents:
            continue
        given = example_settings(compose.parent)
        for name, default, fixed in PORT.findall(compose.read_text("utf-8")):
            port = int(fixed or given.get(name, default))
            taken[port] = compose.relative_to(CONTAINERS).as_posix()
    return taken


def statements(script: str) -> list[str]:
    """The SQL statements a setup script hands psql, one per line."""
    return re.findall(r'^\s*"([^"]*;)" \\$', script, re.M)


def around_role(script: str, role: str) -> tuple[list[str], str]:
    """What a setup script runs between the BEGIN before it makes
    ``role`` and that statement, and the statement after it."""
    sql = statements(script)
    create = next(i for i, line in enumerate(sql) if f"CREATE ROLE {role} " in line)
    begin = max(i for i, line in enumerate(sql[:create]) if line == "BEGIN;")
    return sql[begin + 1 : create], sql[create + 1]
