"""The demo of containers/demo/mailbox-service: where it listens, what its
scripts need, what it prints and which addresses it writes to."""

from __future__ import annotations

import re
import sys

from .compose_helpers import (
    CONTAINERS,
    internal,
    networks_of,
    ports_elsewhere,
    published,
)
from .content_helpers import ADDRESS
from .demo_helpers import imports, mounts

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
