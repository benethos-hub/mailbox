"""The memory limits of containers/: every container of the service has
2 GiB and every container of the MCP server 1 GiB, in the folders an
operator runs, in the demos and in development. A limit is a net for
the host, not a sizing: docs/mailbox-service/SIZING.md."""

from __future__ import annotations

import re
from pathlib import Path

from .compose_helpers import CONTAINERS, block, section, services
from .repository_helpers import ROOT

SERVICE, MCP = "2g", "1g"
GIB = 1024**3
# The folders the limits hold in. The agents have none yet, and the
# agents' live setup, the security test and the three test folders run
# on a machine of their own for a while.
FOLDERS = (
    "production/mailbox-service",
    "production/mailbox-service-with-mcp-connector",
    "demo/mailbox-service",
    "demo/mailbox-service-with-mcp-connector",
    "development/mailbox-service",
)
# Every container of one of the two images, and the limit of each.
EXPECTED = {
    "production/mailbox-service/compose.yaml": {"mailbox-service": SERVICE},
    "production/mailbox-service/mcp.yaml": {"mailbox-mcp": MCP},
    "production/mailbox-service/compose.override.yaml.example": {
        "mcp-assistant": MCP,
        "mcp-agent": MCP,
    },
    "production/mailbox-service-with-mcp-connector/compose.yaml": {
        "mailbox-service": SERVICE,
        "mcp-connector": MCP,
    },
    "production/mailbox-service-with-mcp-connector/mcp.yaml": {"mailbox-mcp": MCP},
    "demo/mailbox-service/compose.yaml": {
        "mailbox-service": SERVICE,
        "tools": SERVICE,
        "mailbox-mcp": MCP,
    },
    "demo/mailbox-service-with-mcp-connector/compose.yaml": {
        "mailbox-service": SERVICE,
        "tools": SERVICE,
        "mailbox-mcp": MCP,
    },
    "development/mailbox-service/compose.yaml": {
        "mailbox-service": SERVICE,
        "mailbox-mcp": MCP,
    },
}
IMAGES = {
    "benethos-mailbox-service": SERVICE,
    "MAILBOX_DEMO_SERVICE_IMAGE": SERVICE,
    "benethos-mailbox-mcp": MCP,
    "MAILBOX_DEMO_MCP_IMAGE": MCP,
}


def _files() -> list[Path]:
    return sorted(
        path
        for folder in FOLDERS
        for path in (CONTAINERS / folder).iterdir()
        if path.name.endswith((".yaml", ".yaml.example"))
    )


def _key(lines: str, key: str) -> str | None:
    """The value a service names for ``key``, a key of its own depth."""
    found = re.search(rf"^    {key}: (.+)$", lines, re.M)
    return found.group(1).strip() if found else None


def _extended(text: str, lines: str) -> tuple[str, str] | None:
    """The file and the service a service extends, named in its block or
    in the anchor it merges."""
    named = section(lines, 4, "extends")
    merged = re.search(r"^    <<: \*([\w-]+)$", lines, re.M)
    if not named and merged:
        anchor = re.search(
            rf"^x-[\w-]+: &{merged.group(1)}\n((?:  .*\n|\n)+)", text, re.M
        )
        named = section(anchor.group(1), 2, "extends") if anchor else []
    found = dict(line.strip().split(": ", 1) for line in named)
    return (found["file"], found["service"]) if found else None


def _resolved(path: Path, service: str) -> dict[str, str | None]:
    """The image, the limit and the restart of a service, its own or
    what it takes over from the service it extends."""
    text = path.read_text("utf-8")
    lines = block(text, service)
    own = {key: _key(lines, key) for key in ("image", "mem_limit", "restart")}
    base = _extended(text, lines)
    if base is None:
        return own
    taken = _resolved(path.parent / base[0], base[1])
    return {key: value or taken[key] for key, value in own.items()}


def _ours() -> dict[str, dict[str, dict[str, str | None]]]:
    """Every container of the service's or the MCP server's image, by
    its compose file and its name."""
    found: dict[str, dict[str, dict[str, str | None]]] = {}
    for path in _files():
        for service in services(path.read_text("utf-8")):
            resolved = _resolved(path, service)
            if any(name in (resolved["image"] or "") for name in IMAGES):
                name = path.relative_to(CONTAINERS).as_posix()
                found.setdefault(name, {})[service] = resolved
    return found


def test_every_container_of_the_service_and_the_mcp_server_has_its_limit() -> None:
    """2 GiB for the service's image and 1 GiB for the MCP server's,
    also where a service takes its image over from a template."""
    limits = {
        name: {service: resolved["mem_limit"] for service, resolved in found.items()}
        for name, found in _ours().items()
    }

    assert limits == EXPECTED


def test_the_limit_follows_the_image() -> None:
    """No container gets the other image's limit by a copied line."""
    for name, found in _ours().items():
        for service, resolved in found.items():
            image = resolved["image"] or ""
            wanted = next(limit for key, limit in IMAGES.items() if key in image)
            assert resolved["mem_limit"] == wanted, (name, service)


def test_a_container_that_passes_its_limit_starts_again() -> None:
    """The limit ends the container, the restart policy brings it back.
    The demo's tools container runs one script and ends by itself."""
    without = sorted(
        (name, service)
        for name, found in _ours().items()
        for service, resolved in found.items()
        if resolved["restart"] != "unless-stopped"
    )

    assert without == [
        ("demo/mailbox-service-with-mcp-connector/compose.yaml", "tools"),
        ("demo/mailbox-service/compose.yaml", "tools"),
    ]


def test_a_limit_is_written_in_one_form() -> None:
    """One key, mem_limit, which docker compose applies without a swarm,
    and no limit under deploy beside it."""
    for path in _files():
        text = path.read_text("utf-8")
        assert set(re.findall(r"^\s+mem_limit: (.+)$", text, re.M)) <= {SERVICE, MCP}
        assert not re.search(r"^\s+(deploy|mem_reservation|memswap_limit):", text, re.M)


def test_the_alert_on_memory_fires_at_three_quarters_of_the_limit() -> None:
    """The service's rule names 1.5 GiB, which follows the 2 GiB here."""
    rules = (
        ROOT / "packages/mailbox-service/src/benethos_mailbox_service"
        "/web/api/alert_rules.yml"
    ).read_text("utf-8")
    limit = int(SERVICE.removesuffix("g")) * GIB

    threshold = re.search(
        r"expr: process_resident_memory_bytes > ([\d.]+) \* 1024 \* 1024 \* 1024 and ",
        rules,
        re.M,
    )

    assert threshold is not None
    assert float(threshold.group(1)) * GIB == 0.75 * limit


def test_the_document_names_both_limits() -> None:
    """SIZING.md is where an operator reads what a limit stands on."""
    document = (ROOT / "docs/mailbox-service/SIZING.md").read_text("utf-8")

    assert "`mem_limit: 2g`" in document and "`mem_limit: 1g`" in document
