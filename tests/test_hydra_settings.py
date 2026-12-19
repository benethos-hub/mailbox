"""The settings every Ory Hydra of containers/ runs with.

Hydra exchanges the refresh token at every renewal. Without a grace time
the previous one used once more ends the whole chain, so a renewal whose
answer is lost and that the client repeats ends the connection. Every
compose file whose service serves Hydra keeps the previous token good
for 30 seconds or more, also one a later stage adds.
"""

from __future__ import annotations

import re

import pytest

from .demo_helpers import CONTAINERS, section

GRACE = "OAUTH2_GRANT_REFRESH_TOKEN_ROTATION_GRACE_PERIOD"
LEAST_SECONDS = 30
# A duration as Hydra reads it, in the units a compose file here uses.
DURATION = re.compile(r"^(\d+)(s|m)$")
UNIT = {"s": 1, "m": 60}


def services(compose: str) -> dict[str, list[str]]:
    """The lines of each service of a compose file, by its name."""
    found: dict[str, list[str]] = {}
    name = ""
    for line in section(compose, 0, "services"):
        if len(line) - len(line.lstrip()) == 2:
            name = line.strip().removesuffix(":")
            found[name] = []
        elif name:
            found[name].append(line)
    return found


def serves_hydra(lines: list[str]) -> bool:
    text = "\n".join(lines)
    return (
        "image: oryd/hydra:" in text
        and re.search(r"command: \[\"serve\"", text) is not None
    )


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
        if serves_hydra(lines) and (grace_seconds(lines) or 0) < LEAST_SECONDS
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
    assert (
        "demo/mailbox-service-with-mcp-connector/compose.yaml",
        "hydra",
    ) in found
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
    command: ["serve", "all"]
    environment:
      STRATEGIES_ACCESS_TOKEN: opaque
{grace}
  other:
    image: postgres:19
"""


@pytest.mark.parametrize(
    ("grace", "held"),
    [
        ("", ["hydra"]),
        (f"      {GRACE}: 10s", ["hydra"]),
        (f"      {GRACE}: 30s", []),
        (f"      {GRACE}: 1m", []),
    ],
)
def test_a_new_hydra_without_the_grace_time_is_named(
    grace: str, held: list[str]
) -> None:
    assert short(NEW.format(grace=grace)) == held
