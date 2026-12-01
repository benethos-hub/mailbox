"""The folders of containers/ as their documents and other folders
expect them: host ports that do not meet, and the files a README tells
to download."""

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
