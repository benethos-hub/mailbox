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
# The options that leave an internal bridge no address on the host.
ISOLATED = (
    "com.docker.network.bridge.gateway_mode_ipv4: isolated",
    "com.docker.network.bridge.gateway_mode_ipv6: isolated",
)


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


def compose_files(root: Path = CONTAINERS) -> list[Path]:
    """Every file under ``root`` compose reads as a project or as a part
    of one, the example a person copies among them."""
    return sorted(
        path
        for pattern in ("compose*.yaml", "mcp.yaml", "compose*.yaml.example")
        for path in root.rglob(pattern)
    )


def published(compose: str) -> list[str]:
    """The entries of every ports: list of a compose file, as they stand.
    A list this reader does not follow fails instead of being left out."""
    found: list[str] = []
    inside = False
    for line in compose.splitlines():
        entry = line.strip()
        if re.match(r"\s+ports:", line):
            assert entry.split(" #")[0] == "ports:", f"not one entry per line: {entry}"
            inside = True
        elif inside and entry.startswith("- "):
            found.append(entry.removeprefix("- ").split(" #")[0].strip("\"'"))
        elif entry and not entry.startswith("#"):
            inside = False
    return found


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


def guard(role: str) -> str:
    """The statement that makes ``role`` unless it is there, as a setup
    script writes it inside its double quotes."""
    return (
        "DO \\$do\\$ BEGIN IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles"
        f" WHERE rolname = '{role}') THEN CREATE ROLE {role}; END IF; END \\$do\\$;"
    )


def made_again(script: str) -> list[str]:
    """The statements that fail when a run before made their object:
    a CREATE ROLE outside a guard, a CREATE SCHEMA without IF NOT
    EXISTS."""
    return [
        line
        for line in statements(script)
        if ("CREATE ROLE" in line and not line.startswith("DO "))
        or ("CREATE SCHEMA" in line and "IF NOT EXISTS" not in line)
    ]


def around_role(script: str, role: str) -> tuple[list[str], str]:
    """What a setup script runs between the BEGIN before it gives
    ``role`` its password and that statement, and the statement after
    it."""
    sql = statements(script)
    given = next(
        i
        for i, line in enumerate(sql)
        if f" ROLE {role} " in line and "PASSWORD" in line
    )
    begin = max(i for i, line in enumerate(sql[:given]) if line == "BEGIN;")
    return sql[begin + 1 : given], sql[given + 1]


# A published port on the loopback address, given or with a default.
PUBLISHED = re.compile(r'"127\.0\.0\.1:(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+"')


def host_ports(folder: str) -> set[int]:
    """The host ports the compose files of ``folder`` publish, as its
    example settings set them where they name the port."""
    place = CONTAINERS / folder
    given = example_settings(place)
    ports: set[int] = set()
    for compose in place.glob("compose*.yaml"):
        for name, default, fixed in PUBLISHED.findall(compose.read_text("utf-8")):
            ports.add(int(fixed or given.get(name, default)))
    return ports
