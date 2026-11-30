"""The folders of containers/ as their documents and other folders
expect them: host ports that do not meet, and the files a README tells
to download."""

from __future__ import annotations

import itertools
import re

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
