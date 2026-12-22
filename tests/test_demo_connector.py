"""The demo with the connector of
containers/demo/mailbox-service-with-mcp-connector: where it listens,
what its scripts need, what it prints, which addresses it writes to and
what it lets out."""

from __future__ import annotations

import re
import sys

from .compose_helpers import (
    CONTAINERS,
    block,
    internal,
    joined,
    neighbours,
    networks_of,
    ports_elsewhere,
    published,
    services,
)
from .content_helpers import ADDRESS
from .demo_helpers import imports, mounts
from .repository_helpers import ROOT

CONNECTOR = CONTAINERS / "demo/mailbox-service-with-mcp-connector"
DOOR = 37443
# A secret setup.sh holds in a variable while it runs.
SECRETS = ("$one_time", "$stalwart_admin", "$role")


def _compose() -> str:
    return (CONNECTOR / "compose.yaml").read_text("utf-8")


def _setup() -> str:
    return (CONNECTOR / "setup.sh").read_text("utf-8")


def test_only_caddy_listens_and_on_the_loopback_address_alone() -> None:
    """One door, for the proxy that ends TLS on this machine, and no
    other port."""
    compose = _compose()

    assert published(compose) == [f"127.0.0.1:{DOOR}:8080"]
    _, caddy = networks_of(compose, "caddy")
    assert "ports:" in caddy


def test_it_meets_no_port_of_another_folder() -> None:
    """It may run beside every other setup of containers/, the demo
    among them."""
    taken = ports_elsewhere(CONNECTOR)

    assert len(taken) > 10, taken
    assert DOOR not in taken, taken.get(DOOR)


def test_the_mail_server_has_no_way_out() -> None:
    """Stalwart is on an internal network alone and publishes no port,
    so no mail leaves it whatever its own rule says."""
    compose = _compose()
    joined, stalwart = networks_of(compose, "stalwart")

    assert joined == ["mail"]
    assert "ports:" not in stalwart
    assert internal(compose, "mail")


def test_the_databases_have_no_way_out() -> None:
    compose = _compose()
    for name, network in (("postgres", "inside"), ("hydra-postgres", "hydra-database")):
        joined, block = networks_of(compose, name)
        assert joined == [network], name
        assert "ports:" not in block, name
        assert internal(compose, network), network


def test_caddy_alone_is_on_a_network_with_a_way_out() -> None:
    """Its published port needs one. The service, the MCP server, Hydra
    and the setup's tools reach nothing outside the demo, also a mail
    server a visitor adds in the UI."""
    compose = _compose()
    opened = {
        name
        for name, networks in joined(compose).items()
        if not all(internal(compose, network) for network in networks)
    }

    assert opened == {"caddy"}
    assert joined(compose)["caddy"] == ["front", "door"]


def test_hydras_admin_api_is_reached_by_the_service_alone() -> None:
    """It accepts a sign-in and a consent for any user and asks for no
    credential. Beside the service only Hydra's own containers share a
    network with it. Caddy, the MCP server and the setup's tools do
    not."""
    compose = _compose()

    assert neighbours(compose, "hydra-admin") == {
        "mailbox-service",
        "hydra-postgres",
        "hydra-migrate",
        "hydra-public",
    }
    assert "MAILBOX_SERVICE_CONNECT_ADMIN_URL: http://hydra-admin:4445" in compose


def test_every_module_a_script_imports_is_mounted() -> None:
    """The scripts run from /env of the tools container on the service's
    image: the standard library, cryptography of the service, and what
    is mounted beside them at /env."""
    mounted = mounts(CONNECTOR)
    assert {"connector", "demo", "prepare", "seed", "inside", "mail"} <= set(mounted)
    for name, source in sorted(mounted.items()):
        assert (CONNECTOR / source).is_file(), source
        own = imports(CONNECTOR, source) - set(sys.stdlib_module_names)
        own -= {"__future__", "cryptography"}
        assert own <= set(mounted), f"{name}.py imports {own}"


def test_the_setup_prints_no_password_and_names_its_file() -> None:
    """The administrator's password stays in secrets/service-admin, which
    the closing lines name. No line that prints shows a secret."""
    setup = _setup()
    closing = setup[setup.rindex("cat >&2 <<DONE") :]

    assert "secrets/service-admin" in closing
    for line in setup.splitlines():
        if re.match(r"\s*(say|echo|printf)\b", line):
            assert not any(secret in line for secret in SECRETS), line
    assert not any(secret in closing for secret in SECRETS)


def test_it_names_its_own_addresses_alone() -> None:
    """Every mail address of its files is on the demo's own domain. The
    files the repository keeps, not the .env a run leaves beside them."""
    found = {
        (path.name, match.group(0))
        for path in sorted(CONNECTOR.iterdir())
        if path.suffix in {".py", ".sh", ".yaml", ".md"} or path.name == "Caddyfile"
        for match in ADDRESS.finditer(path.read_text("utf-8"))
        if match.group(2).lower() != "demo.test"
    }

    assert found == set()


def test_it_checks_its_mail_stays_inside_after_the_seed() -> None:
    """setup.sh runs inside.py after the seed and removes the setup when
    it fails."""
    setup = _setup()

    assert setup.index("/env/demo.py seed") < setup.index("/env/inside.py")
    after = setup[setup.index("/env/inside.py") :]
    assert after.index("down --volumes") < after.index("exit 1")
    assert "MAIL_DOMAIN: demo.test" in _compose()


def test_an_image_without_connected_apps_is_refused_before_anything_goes() -> None:
    """The check comes before an earlier run is removed or anything
    starts, and names no version."""
    setup = _setup()
    refused = setup.index("have no connected apps")

    assert refused < setup.index('say "removing an earlier run"')
    assert refused < setup.index(" up -d")
    said = setup[refused : setup.index("exit 1", refused)]
    assert "MAILBOX_DEMO_SERVICE=local" in said
    assert not re.search(r"\d+\.\d+", said)


def test_the_mcp_image_is_asked_for_the_program_the_folder_starts() -> None:
    """Asked by the module of the program, which an image of before the
    three programs does not have."""
    [program] = re.findall(r'^    command: \["(\w+)"\]$', _compose(), re.M)
    asked = f"benethos_mailbox_mcp.programs.{program}"

    assert f'"import {asked}"' in _setup()
    source = ROOT / "packages/mailbox-mcp/src" / asked.replace(".", "/")
    assert (source / "__init__.py").is_file()


# What the one door routes, and where: the MCP server and its document,
# Hydra's public paths, the pages of the UI.
ROUTES = {
    "mailbox-mcp:8000": {
        "/mcp",
        "/mcp/*",
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/*",
    },
    "hydra-public:4444": {
        "/oauth2/*",
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
        "/.well-known/jwks.json",
        "/userinfo",
    },
    "mailbox-service:8080": {"/ui", "/ui/*"},
}


def _routes() -> tuple[dict[str, set[str]], list[str]]:
    """The paths each upstream gets, and the blocks of handle without a
    matcher."""
    caddy = (CONNECTOR / "Caddyfile").read_text("utf-8")
    matchers = dict(
        (name, set(paths.split()))
        for name, paths in re.findall(r"^\s*@(\w+) path (.+)$", caddy, re.M)
    )
    routed: dict[str, set[str]] = {}
    for name, body in re.findall(
        r"^\s*handle @(\w+) \{\n(.*?)^\t\}", caddy, re.M | re.S
    ):
        upstream = re.search(r"reverse_proxy (\S+)", body)
        assert upstream, name
        assert "header_up X-Forwarded-Proto https" in body, name
        routed.setdefault(upstream.group(1), set()).update(matchers[name])
    bare = re.findall(r"^\s*handle \{\n(.*?)^\t\}", caddy, re.M | re.S)
    return routed, bare


def test_a_request_to_hydra_is_64_kb_at_most() -> None:
    """The registration takes no credential and goes to Hydra past the
    service and its limits."""
    caddy = (CONNECTOR / "Caddyfile").read_text("utf-8")
    route = re.search(r"^\thandle @hydra \{\n(.*?)^\t\}", caddy, re.M | re.S)
    assert route
    assert re.search(r"request_body \{\s*max_size 64KB\s*\}", route.group(1))


def test_the_door_routes_the_named_paths_and_no_other() -> None:
    """The REST API, the health and metrics of the service and Hydra's
    admin API are never routed, and nothing falls through to the
    service."""
    routed, bare = _routes()

    assert routed == ROUTES
    every = set().union(*routed.values())
    for path in every:
        assert not path.startswith(("/v1", "/admin", "/health", "/metrics")), path
    assert [body.split() for body in bare] == [["respond", "404"]]


def test_the_mcp_server_is_the_oauth_program() -> None:
    """The image's program is named as the command, the old setting of
    the way is gone."""
    found = block(_compose(), "mailbox-mcp")
    assert 'command: ["oauth"]' in found
    assert "MAILBOX_MCP_CALLERS" not in _compose()


def test_the_readme_names_every_container() -> None:
    """The table What runs of the README names each service of
    compose.yaml but the tools of setup.sh, and no other."""
    text = (CONNECTOR / "README.md").read_text("utf-8")
    table = text.partition("## What runs")[2].partition("\n## ")[0]
    rows = set(re.findall(r"^\| `([a-z-]+)` \|", table, re.MULTILINE))
    assert rows == set(services(_compose())) - {"tools"}
