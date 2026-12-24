"""The memory limits of containers/: every container of the service has
2 GiB and every container of the MCP server 1 GiB, in the folders an
operator runs, in the demos and in development. A limit is a net for
the host, not a sizing: docs/mailbox-service/SIZING.md. And how long
Docker waits at a stop, held to what the service takes to end."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benethos_mailbox_service.cli import serve
from benethos_mailbox_service.data.providers import mailserver

from .compose_helpers import CONTAINERS, block, compose_files, section, services
from .repository_helpers import ROOT, job_of, read

SERVICE, MCP = "2g", "1g"
GIB = 1024**3
# The folders that run one of the two images without a limit: the agents'
# live setup and the security test run on a machine of their own for a
# while. A new folder sets the limits, or is named here.
WITHOUT = {"live/mailbox-agents", "pentest/mailbox-service"}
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


Resolved = dict[str, str | None]
KEYS = ("image", "mem_limit", "memswap_limit", "restart", "stop_grace_period")


def _key(lines: str, key: str, depth: int = 4) -> str | None:
    """The value a mapping names for ``key`` at its depth."""
    found = re.search(rf"^{' ' * depth}{key}: (.+)$", lines, re.M)
    return found.group(1).strip() if found else None


def _merged(text: str, lines: str) -> str:
    """The lines of the anchor a service merges, or none."""
    if not re.search(r"^    <<:", lines, re.M):
        return ""
    name = re.search(r"^    <<: \*([\w-]+)$", lines, re.M)
    assert name, "a merge this reader does not follow"
    anchor = re.search(rf"^x-[\w-]+: &{name.group(1)}\n((?:  .*\n|\n)+)", text, re.M)
    assert anchor, f"no anchor {name.group(1)}"
    return anchor.group(1)


def _extended(lines: str, depth: int) -> tuple[str | None, str] | None:
    """The file, or none for its own, and the service that ``lines``
    extend at ``depth``."""
    if not re.search(rf"^{' ' * depth}extends:", lines, re.M):
        return None
    named = section(lines, depth, "extends")
    found = dict(line.strip().split(": ", 1) for line in named)
    assert "service" in found, "an extends this reader does not follow"
    return found.get("file"), found["service"]


def _resolved(path: Path, service: str) -> Resolved:
    """The keys of ``KEYS`` a service has: its own, those
    of the anchor it merges, or what it takes over from the service it
    extends. A form this reader does not follow fails: left out, the
    service would pass without a limit."""
    text = path.read_text("utf-8")
    assert service in services(text), f"{path} has no service {service}"
    lines = block(text, service)
    merged = _merged(text, lines)
    found = {key: _key(lines, key) or _key(merged, key, 2) for key in KEYS}
    base = _extended(lines, 4) or _extended(merged, 2)
    if base is None:
        return found
    taken = _resolved(path.parent / base[0] if base[0] else path, base[1])
    return {key: value or taken[key] for key, value in found.items()}


def _all(root: Path = CONTAINERS) -> dict[str, dict[str, Resolved]]:
    """Every container of the service's or the MCP server's image under
    ``root``, by its compose file and its name."""
    found: dict[str, dict[str, Resolved]] = {}
    for path in compose_files(root):
        for service in services(path.read_text("utf-8")):
            resolved = _resolved(path, service)
            if not resolved["image"]:
                # A part that adds to a service of compose.yaml beside it.
                whole = path.with_name("compose.yaml")
                assert path != whole, f"{path}: {service} names no image"
                assert service in services(whole.read_text("utf-8")), (path, service)
                continue
            if any(name in resolved["image"] for name in IMAGES):
                name = path.relative_to(root).as_posix()
                found.setdefault(name, {})[service] = resolved
    return found


def _folder(name: str) -> str:
    return Path(name).parent.as_posix()


def _ours() -> dict[str, dict[str, Resolved]]:
    """Those of the folders that set limits."""
    return {name: of for name, of in _all().items() if _folder(name) not in WITHOUT}


def test_every_container_of_the_service_and_the_mcp_server_has_its_limit() -> None:
    """2 GiB for the service's image and 1 GiB for the MCP server's,
    also where a service takes its image over from a template."""
    limits = {
        name: {service: resolved["mem_limit"] for service, resolved in found.items()}
        for name, found in _ours().items()
    }

    assert limits == EXPECTED


def test_no_container_takes_swap_beside_its_limit() -> None:
    """With mem_limit alone Docker lets a container use as much swap
    again, so it ends at twice the number (measured 2026-12-24)."""
    for name, found in _ours().items():
        for service, resolved in found.items():
            assert resolved["memswap_limit"] == resolved["mem_limit"], (name, service)


def _seconds(value: str) -> int:
    assert re.fullmatch(r"\d+s", value), value
    return int(value.removesuffix("s"))


def test_docker_waits_until_the_service_ends_by_itself() -> None:
    """A stop of the service takes the time of the requests under way and
    then that of a send. Docker ends it after its own time, ten seconds
    unless named, without a last line in the log."""
    longest = serve.FINISH + mailserver.SEND_GRACE
    named = {
        (name, service): resolved["stop_grace_period"]
        for name, found in _ours().items()
        for service, resolved in found.items()
        if resolved["mem_limit"] == SERVICE and resolved["restart"]
    }
    assert len(named) == 5
    for place, period in named.items():
        assert period is not None, place
        assert longest + 5 <= _seconds(period) <= longest + 30, place


def test_the_folders_without_a_limit_are_named() -> None:
    """Each of them runs one of the two images and sets no limit, or it
    leaves the list."""
    bare = {
        _folder(name)
        for name, found in _all().items()
        if not any(resolved["mem_limit"] for resolved in found.values())
    }
    assert bare == WITHOUT


TEMPLATE = """services:
  mailbox-mcp:
    image: ghcr.io/example/benethos-mailbox-mcp:1
    mem_limit: 1g
    restart: unless-stopped
"""


def test_the_reader_finds_a_new_folder_without_a_limit(tmp_path: Path) -> None:
    folder = tmp_path / "production/new"
    folder.mkdir(parents=True)
    text = TEMPLATE.replace("    mem_limit: 1g\n", "")
    (folder / "compose.yaml").write_text(text, "utf-8")
    [found] = _all(tmp_path)["production/new/compose.yaml"].values()
    assert found["mem_limit"] is None


@pytest.mark.parametrize(
    "form",
    [
        "    extends:\n      file: mcp.yaml\n      service: mailbox-mcp\n",
        "    <<: *instance\n",
    ],
)
def test_the_reader_follows_a_template(form: str, tmp_path: Path) -> None:
    (tmp_path / "mcp.yaml").write_text(TEMPLATE, "utf-8")
    (tmp_path / "compose.yaml").write_text(
        "x-instance: &instance\n"
        "  extends:\n    file: mcp.yaml\n    service: mailbox-mcp\n\n"
        f"services:\n  one:\n{form}",
        "utf-8",
    )
    assert _all(tmp_path)["compose.yaml"]["one"]["mem_limit"] == MCP


@pytest.mark.parametrize(
    "form",
    [
        "    extends: {file: mcp.yaml, service: mailbox-mcp}\n",
        "    extends:\n      file: mcp.yaml\n      service: another\n",
        "    <<: [*one, *two]\n",
        "    <<: *missing\n",
        "    build: .\n",
    ],
)
def test_the_reader_refuses_what_it_does_not_follow(form: str, tmp_path: Path) -> None:
    """Compose reads some of them as it reads the others, so the service
    would be left out of every test here without a word."""
    (tmp_path / "mcp.yaml").write_text(TEMPLATE, "utf-8")
    (tmp_path / "compose.yaml").write_text(f"services:\n  one:\n{form}", "utf-8")
    with pytest.raises(AssertionError):
        _all(tmp_path)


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
    """The keys docker compose applies without a swarm, and no limit under
    deploy beside them."""
    for path in compose_files():
        text = path.read_text("utf-8")
        assert set(re.findall(r"^\s+mem_limit: (.+)$", text, re.M)) <= {SERVICE, MCP}
        assert not re.search(r"^\s+(deploy|mem_reservation):", text, re.M)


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
    raised = re.findall(r"^    (mem_limit|memswap_limit): (\w+)$", document, re.M)
    assert [key for key, _ in raised] == ["mem_limit", "memswap_limit"]
    assert len({value for _, value in raised}) == 1


def test_the_ci_reads_the_alerts_with_a_pinned_prometheus() -> None:
    """The job takes the image from the agents' live setup, by tag and
    digest, and runs both commands of promtool on files that exist."""
    job = job_of(read("ci.yml"), "alert-rules")
    [compose] = re.findall(r"^ +(containers/\S+)\)$", job, re.M)
    images = re.findall(
        r"^ *image: (prom/prometheus:.*)$", (ROOT / compose).read_text("utf-8"), re.M
    )
    assert len(images) == 1
    assert re.fullmatch(r"prom/prometheus:v[\d.]+@sha256:[0-9a-f]{64}", images[0])
    ran = re.findall(r"^ +promtool (\w+) rules /service/(\S+)$", job, re.M)
    assert [command for command, _ in ran] == ["check", "test"]
    for _, path in ran:
        assert (ROOT / "packages/mailbox-service" / path).is_file(), path
