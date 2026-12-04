"""The folders of containers/ as their documents and other folders
expect them: host ports that do not meet, the files a README tells to
download, and the security test with no way out."""

from __future__ import annotations

import itertools
import re
import subprocess

from .repository_helpers import ROOT

CONTAINERS = ROOT / "containers"
# The agents' folders a host may run side by side.
AGENT_FOLDERS = (
    "development/mailbox-agents",
    "production/mailbox-agents",
    "live/mailbox-agents",
)
# A published port on the loopback address, given or with a default.
PUBLISHED = re.compile(r'"127\.0\.0\.1:(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+"')
SETTING = re.compile(r"^([A-Z_]+)=(\d+)$", re.M)


def _host_ports(folder: str) -> set[int]:
    """The host ports the compose files of ``folder`` publish, as its
    example settings set them where they name the port."""
    place = CONTAINERS / folder
    example = place / ".env.example"
    given: dict[str, str] = {}
    if example.is_file():
        given = dict(SETTING.findall(example.read_text("utf-8")))
    ports: set[int] = set()
    for compose in place.glob("compose*.yaml"):
        for name, default, fixed in PUBLISHED.findall(compose.read_text("utf-8")):
            ports.add(int(fixed or given.get(name, default)))
    return ports


def test_the_agents_folders_publish_ports_apart() -> None:
    """Development, production and the live setup on one host: no port
    of one is a port of another."""
    found = {folder: _host_ports(folder) for folder in AGENT_FOLDERS}
    assert all(found.values()), found
    for one, other in itertools.combinations(AGENT_FOLDERS, 2):
        assert not found[one] & found[other], (one, other, found[one] & found[other])


def test_the_production_readme_downloads_every_file_of_its_folder() -> None:
    """The loop of "Get the folder" names the files of the folder as git
    keeps them, no more and no fewer."""
    folder = "containers/production/mailbox-service"
    readme = (ROOT / folder / "README.md").read_text("utf-8")
    found = re.search(r"^for file in (.*?); do$", readme, re.M | re.S)
    assert found, "the README has no loop over its files"
    named = set(found.group(1).replace("\\", " ").split())
    kept = subprocess.run(
        ["git", "ls-files", folder],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert named == {path.removeprefix(f"{folder}/") for path in kept}


def _blocks(text: str, indent: int) -> dict[str, list[str]]:
    """The entries of a mapping at ``indent`` spaces, each with the lines
    below it, as compose writes services and networks."""
    found: dict[str, list[str]] = {}
    name = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if depth < indent:
            name = None
        elif depth == indent and stripped.endswith(":"):
            name = stripped[:-1]
            found[name] = []
        elif name is not None:
            found[name].append(stripped)
    return found


def _top(text: str, key: str) -> str:
    """The lines of a top-level key of a compose file."""
    found = re.search(rf"^{key}:\n(.*?)(?=^\S|\Z)", text, re.M | re.S)
    assert found, f"no {key}"
    return found.group(1)


def _closed(text: str) -> None:
    """No port, no network with a way out, no service on the default
    network compose would make."""
    assert not re.search(r"^\s+(ports|expose):", text, re.M), "a port"
    networks = _blocks(_top(text, "networks"), 2)
    assert networks, "no network"
    open_ = [name for name, lines in networks.items() if "internal: true" not in lines]
    assert not open_, f"not internal: {open_}"
    for name, lines in _blocks(_top(text, "services"), 2).items():
        modes = [line for line in lines if line.startswith("network_mode:")]
        assert modes in ([], ["network_mode: none"]), name
        assert "networks:" in lines or modes, f"{name} would get the default network"


def test_the_security_test_has_no_way_out() -> None:
    """The instance of the security test is attacked on purpose: its
    compose file publishes no port, every network it makes is internal,
    and each service is on such a network or on none at all."""
    text = (CONTAINERS / "pentest/mailbox-service/compose.yaml").read_text("utf-8")
    services = _blocks(_top(text, "services"), 2)
    assert {"stalwart", "mailbox-service", "zap", "nuclei", "schemathesis"} <= set(
        services
    )
    _closed(text)


def test_the_role_password_stands_in_no_log_of_the_database() -> None:
    """setup.sh of production makes the role mailbox with a password. The
    statement runs in a transaction that logs none of its statements,
    also when it fails, so the server's log never holds the password."""
    script = (CONTAINERS / "production/mailbox-service/setup.sh").read_text("utf-8")
    sql = re.findall(r'^\s*"([^"]*;)" \\$', script, re.M)
    create = next(i for i, line in enumerate(sql) if "CREATE ROLE mailbox" in line)
    begin = max(i for i, line in enumerate(sql[:create]) if line == "BEGIN;")
    assert sql[begin + 1 : create] == [
        "SET LOCAL log_statement = 'none';",
        "SET LOCAL log_min_duration_statement = -1;",
        "SET LOCAL log_min_error_statement = 'panic';",
    ]
    assert sql[create + 1] == "COMMIT;"
