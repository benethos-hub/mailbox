"""The settings every Ory Hydra of containers/ runs with.

Hydra exchanges the refresh token at every renewal. Without a grace time
the previous one used once more ends the whole chain, so a renewal whose
answer is lost and that the client repeats ends the connection. Every
compose file whose service serves Hydra keeps the previous token good
for 30 seconds or more, also one a later stage adds. Of a Hydra split
into its public and its admin API, the public one issues and renews the
tokens, so its grace time counts.
"""

from __future__ import annotations

import re

import pytest

from .compose_helpers import CONTAINERS, services

GRACE = "OAUTH2_GRANT_REFRESH_TOKEN_ROTATION_GRACE_PERIOD"
LEAST_SECONDS = 30
# A duration as Hydra reads it, in the units a compose file here uses.
DURATION = re.compile(r"^(\d+)(s|m)$")
UNIT = {"s": 1, "m": 60}


def command(lines: list[str]) -> list[str]:
    """The words of a service's command, written as a list in brackets,
    as a string, or as a list of lines."""
    for at, line in enumerate(lines):
        key, _, value = line.strip().partition(":")
        if key != "command":
            continue
        value = value.strip()
        if value.startswith("["):
            return re.findall(r'"([^"]*)"', value)
        if value:
            return value.split()
        depth = len(line) - len(line.lstrip())
        words: list[str] = []
        for below in lines[at + 1 :]:
            if len(below) - len(below.lstrip()) <= depth:
                break
            words.append(below.strip().removeprefix("- ").strip('"'))
        return words
    return []


def serves_hydra(lines: list[str]) -> bool:
    """Whether a service runs Hydra's server, any of its APIs."""
    text = "\n".join(lines)
    return "image: oryd/hydra:" in text and command(lines)[:1] == ["serve"]


def issues_tokens(lines: list[str]) -> bool:
    """Whether a service runs Hydra's public API, which renews tokens."""
    return serves_hydra(lines) and command(lines)[1:2] in (["public"], ["all"])


def grace_seconds(lines: list[str]) -> int | None:
    """The grace time a service sets, in seconds, or None without one."""
    for line in lines:
        key, _, value = line.strip().partition(":")
        if key == GRACE:
            match = DURATION.match(value.strip().strip('"'))
            assert match, f"{GRACE}: {value.strip()} is no duration in s or m"
            return int(match.group(1)) * UNIT[match.group(2)]
    return None


def short(compose: str) -> list[str]:
    """The services that serve Hydra without a grace time of 30 s or more."""
    return [
        name
        for name, lines in services(compose).items()
        if issues_tokens(lines) and (grace_seconds(lines) or 0) < LEAST_SECONDS
    ]


def _hydras() -> list[tuple[str, str]]:
    return [
        (compose.relative_to(CONTAINERS).as_posix(), name)
        for compose in sorted(CONTAINERS.rglob("compose*.yaml"))
        for name, lines in services(compose.read_text("utf-8")).items()
        if serves_hydra(lines)
    ]


def test_every_hydra_keeps_the_previous_refresh_token_a_while() -> None:
    found = _hydras()
    assert ("test-authorization-server/compose.yaml", "hydra") in found
    for name in ("hydra-public", "hydra-admin"):
        for folder in (
            "demo/mailbox-service-with-mcp-connector",
            "production/mailbox-service-with-mcp-connector",
        ):
            assert (f"{folder}/compose.yaml", name) in found
    missing = [
        f"{path}: {name}"
        for path in sorted({p for p, _ in found})
        for name in short((CONTAINERS / path).read_text("utf-8"))
    ]
    assert not missing, f"set {GRACE} to 30s or more:\n  " + "\n  ".join(missing)


def test_the_migration_of_hydra_needs_no_grace_time() -> None:
    """Only a service that serves Hydra is held, not its migration."""
    text = (CONTAINERS / "test-authorization-server/compose.yaml").read_text("utf-8")
    assert not serves_hydra(services(text)["migrate"])


NEW = """\
services:
  hydra:
    image: oryd/hydra:v26.2.0
    {command}
    environment:
      STRATEGIES_ACCESS_TOKEN: opaque
{grace}
  other:
    image: postgres:19
"""


ALL = 'command: ["serve", "all"]'


@pytest.mark.parametrize(
    ("written", "grace", "held"),
    [
        (ALL, "", ["hydra"]),
        (ALL, f"      {GRACE}: 10s", ["hydra"]),
        (ALL, f"      {GRACE}: 30s", []),
        (ALL, f"      {GRACE}: 1m", []),
        ("command: serve all", "", ["hydra"]),
        ("command:\n      - serve\n      - all", "", ["hydra"]),
        ('command: ["serve", "public"]', "", ["hydra"]),
        ('command: ["serve", "public"]', f"      {GRACE}: 30s", []),
        ('command: ["serve", "admin"]', "", []),
        ('command: ["migrate", "sql", "up"]', "", []),
    ],
)
def test_a_new_hydra_without_the_grace_time_is_named(
    written: str, grace: str, held: list[str]
) -> None:
    assert short(NEW.format(command=written, grace=grace)) == held


@pytest.mark.parametrize(
    "written",
    [ALL, "command: serve all", "command:\n      - serve\n      - all"],
)
def test_each_way_to_write_the_command_is_read(written: str) -> None:
    lines = services(NEW.format(command=written, grace=""))["hydra"]
    assert command(lines) == ["serve", "all"]
    assert serves_hydra(lines)
