"""The demo of containers/demo/mailbox-service: where it listens, what its
scripts need, what it prints and which addresses it writes to."""

from __future__ import annotations

import ast
import re
import sys

from .content_helpers import ADDRESS
from .repository_helpers import ROOT

CONTAINERS = ROOT / "containers"
DEMO = CONTAINERS / "demo/mailbox-service"
# A published port of a compose file: an address or none, then the host
# port, given or with a default, then the port of the container.
PORT = re.compile(r'"(?:[0-9.]+:)?(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+(?:/\w+)?"')
SETTING = re.compile(r"^([A-Z_]+)=(\d+)$", re.M)
# A secret setup.sh holds in a variable while it runs.
SECRETS = ("$one_time", "$stalwart_admin")


def _published(compose: str) -> list[str]:
    blocks = re.findall(r"ports:\n((?:[ \t]+- .+\n)+)", compose)
    return [
        entry.strip().removeprefix("- ").strip('"')
        for block in blocks
        for entry in block.splitlines()
    ]


def test_the_demo_listens_on_the_loopback_address_alone() -> None:
    """The service and the MCP server, nothing else, and neither for
    another machine."""
    compose = (DEMO / "compose.yaml").read_text("utf-8")

    assert sorted(_published(compose)) == [
        "127.0.0.1:37000:8000",
        "127.0.0.1:37080:8080",
    ]


def test_the_demo_meets_no_port_of_another_folder() -> None:
    """The demo may run beside every other setup of containers/."""
    taken: dict[int, str] = {}
    for compose in sorted(CONTAINERS.rglob("compose*.yaml")):
        if DEMO in compose.parents:
            continue
        example = compose.parent / ".env.example"
        given = (
            dict(SETTING.findall(example.read_text("utf-8")))
            if example.is_file()
            else {}
        )
        for name, default, fixed in PORT.findall(compose.read_text("utf-8")):
            port = int(fixed or given.get(name, default))
            taken[port] = compose.relative_to(CONTAINERS).as_posix()
    assert len(taken) > 10, taken

    assert not {37080, 37000} & set(taken), {
        port: taken[port] for port in {37080, 37000} & set(taken)
    }


def _mounts() -> dict[str, str]:
    compose = (DEMO / "compose.yaml").read_text("utf-8")
    return dict(
        (name, source)
        for source, name in re.findall(r"- (\S+\.py):/env/(\w+)\.py:ro", compose)
    )


def _imports(path: str) -> set[str]:
    tree = ast.parse((DEMO / path).read_text("utf-8"))
    return {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module
    }


def test_every_module_a_script_of_the_demo_imports_is_mounted() -> None:
    """The scripts run from /env of the tools container on the service's
    image: the standard library, cryptography of the service, and what
    is mounted beside them at /env."""
    mounted = _mounts()
    assert {"demo", "prepare", "seed", "inside", "mail"} <= set(mounted)
    for name, source in sorted(mounted.items()):
        assert (DEMO / source).is_file(), source
        own = _imports(source) - set(sys.stdlib_module_names) - {"__future__"}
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
    prepare = (DEMO / _mounts()["prepare"]).read_text("utf-8")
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


def _section(text: str, indent: int, key: str) -> list[str]:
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


def test_the_mail_server_of_the_demo_has_no_way_out() -> None:
    """Stalwart is on internal networks alone and publishes no port, so
    no mail leaves it whatever its own rule says."""
    compose = (DEMO / "compose.yaml").read_text("utf-8")
    services = "\n".join(_section(compose, 0, "services"))
    stalwart = "\n".join(_section(services, 2, "stalwart"))
    joined = [
        line.strip().removeprefix("- ").removesuffix(":")
        for line in _section(stalwart, 4, "networks")
        if len(line) - len(line.lstrip()) == 6
    ]
    networks = "\n".join(_section(compose, 0, "networks"))

    assert joined == ["mail"]
    assert "ports:" not in stalwart
    for name in joined:
        assert "internal: true" in [
            line.strip() for line in _section(networks, 2, name)
        ], name
