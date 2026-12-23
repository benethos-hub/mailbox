"""The demo of containers/demo/mailbox-service: where it listens, what its
scripts need, what it prints and which addresses it writes to."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest

from .compose_helpers import (
    CONTAINERS,
    internal,
    networks_of,
    ports_elsewhere,
    published,
)
from .content_helpers import ADDRESS
from .demo_helpers import imports, mounts
from .docker_helpers import NEEDS_SH, run_script, stand_in

DEMO = CONTAINERS / "demo/mailbox-service"
# A secret setup.sh holds in a variable while it runs.
SECRETS = ("$one_time", "$stalwart_admin")


def test_the_demo_listens_on_the_loopback_address_alone() -> None:
    """The service and the MCP server, nothing else, and neither for
    another machine."""
    compose = (DEMO / "compose.yaml").read_text("utf-8")

    assert sorted(published(compose)) == [
        "127.0.0.1:37000:8000",
        "127.0.0.1:37080:8080",
    ]


def test_the_demo_meets_no_port_of_another_folder() -> None:
    """The demo may run beside every other setup of containers/."""
    taken = ports_elsewhere(DEMO)
    assert len(taken) > 10, taken

    assert not {37080, 37000} & set(taken), {
        port: taken[port] for port in {37080, 37000} & set(taken)
    }


def test_every_module_a_script_of_the_demo_imports_is_mounted() -> None:
    """The scripts run from /env of the tools container on the service's
    image: the standard library, cryptography of the service, and what
    is mounted beside them at /env."""
    mounted = mounts(DEMO)
    assert {"demo", "prepare", "seed", "inside", "mail"} <= set(mounted)
    for name, source in sorted(mounted.items()):
        assert (DEMO / source).is_file(), source
        own = imports(DEMO, source) - set(sys.stdlib_module_names) - {"__future__"}
        assert own - {"cryptography"} <= set(mounted), f"{name}.py imports {own}"


def test_the_setup_prints_no_password_and_names_its_file() -> None:
    """The administrator's password stays in secrets/service-admin, which
    the closing lines name. No line that prints shows a secret."""
    setup = (DEMO / "setup.sh").read_text("utf-8")
    closing = setup[setup.rindex("cat >&2 <<EOF") :]

    assert "secrets/service-admin" in closing
    for line in setup.splitlines():
        if re.match(r"\s*(say|echo|printf)\b", line):
            assert not any(secret in line for secret in SECRETS), line
    assert not any(secret in closing for secret in SECRETS)
    prepare = (DEMO / mounts(DEMO)["prepare"]).read_text("utf-8")
    assert 'write_secret("service-admin"' in prepare


def test_the_demo_names_its_own_addresses_alone() -> None:
    """Every address of the demo's files is on its own domain, demo.test.
    The one recipient inside.py proves Stalwart refuses lives with the
    security test, whose own test names it."""
    found = {
        (path.name, match.group(0))
        for path in sorted(DEMO.iterdir())
        if path.suffix in {".py", ".sh", ".yaml", ".md"}
        for match in ADDRESS.finditer(path.read_text("utf-8"))
        if match.group(2).lower() != "demo.test"
    }

    assert found == set()


def test_the_demo_checks_its_mail_stays_inside_after_the_seed() -> None:
    """No mail of the demo may reach a real address: setup.sh runs
    inside.py after the seed and removes the demo when it fails."""
    setup = (DEMO / "setup.sh").read_text("utf-8")
    compose = (DEMO / "compose.yaml").read_text("utf-8")

    assert setup.index("/env/demo.py seed") < setup.index("/env/inside.py")
    after = setup[setup.index("/env/inside.py") :]
    assert after.index("down --volumes") < after.index("exit 1")
    assert "MAIL_DOMAIN: demo.test" in compose


def test_the_mail_server_of_the_demo_has_no_way_out() -> None:
    """Stalwart is on internal networks alone and publishes no port, so
    no mail leaves it whatever its own rule says."""
    compose = (DEMO / "compose.yaml").read_text("utf-8")
    joined, stalwart = networks_of(compose, "stalwart")

    assert joined == ["mail"]
    assert "ports:" not in stalwart
    for name in joined:
        assert internal(compose, name), name


@pytest.fixture(params=["mailbox-service", "mailbox-service-with-mcp-connector"])
def made(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """A copy of each demo's folder as a setup left it, with a stand-in
    for docker beside it."""
    copy = tmp_path / "folder"
    shutil.copytree(
        CONTAINERS / "demo" / request.param,
        copy,
        ignore=shutil.ignore_patterns("secrets", ".env"),
    )
    (copy / "secrets").mkdir()
    (copy / ".env").write_text("", encoding="utf-8")
    stand_in(copy)
    return copy


@NEEDS_SH
def test_down_keeps_what_the_next_run_needs_when_docker_is_away(made: Path) -> None:
    """The containers come back with Docker, and without .env compose
    could not remove them any more."""
    code, said, calls = run_script(made, "down.sh", fails="ps")

    assert code != 0 and "Docker does not answer" in said
    assert (made / ".env").exists() and (made / "secrets").exists()
    assert calls == "ps -q\n"


@NEEDS_SH
def test_down_removes_by_label_when_compose_could_not(made: Path) -> None:
    code, _, calls = run_script(made, "down.sh", fails="down --volumes")

    assert code == 0
    assert "\nrm -f an-id\n" in calls
    assert not (made / ".env").exists() and not (made / "secrets").exists()

    (made / ".env").write_text("", encoding="utf-8")
    _, _, calls = run_script(made, "down.sh")
    assert "rm -f" not in calls


@NEEDS_SH
def test_setup_removes_an_earlier_demo_without_its_settings(made: Path) -> None:
    """Its volumes would meet a new master key. The images stay, one
    setup builds them before."""
    (made / ".env").unlink()
    given = {"MAILBOX_DEMO_PUBLIC_URL": "https://demo.example", "MAILBOX_VERSION": "1"}

    _, _, calls = run_script(made, "setup.sh", settings=given)

    before, removed, after = calls.partition("\nrm -f an-id\n")
    assert removed and "compose run" in after and "compose run" not in before
    assert "image rm" not in calls
