"""The demo with the connector of
containers/demo/mailbox-service-with-mcp-connector: where it listens,
what its scripts need, what it prints, which addresses it writes to and
what it lets out."""

from __future__ import annotations

import importlib
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_mcp.rendering import pdf
from benethos_mailbox_mcp.settings import FILE_BYTES
from benethos_mailbox_service.common import mail_sizes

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
from .docker_helpers import NEEDS_SH, run_script, stand_in
from .repository_helpers import ROOT

CONNECTOR = CONTAINERS / "demo/mailbox-service-with-mcp-connector"
DOOR = 37443
# A secret setup.sh holds in a variable while it runs.
SECRETS = ("$one_time", "$stalwart_admin", "$role")
# What Stalwart takes in one APPEND where nothing says another: its
# maxRequestSize for IMAP, 50 MiB in v1.3.2.
APPEND_BYTES = 50 * 1024 * 1024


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


def test_hydra_asks_no_address_of_the_inner_network() -> None:
    """Anyone may register, and a registration may name addresses Hydra
    asks itself. Both its containers run with the same settings."""
    compose = _compose()
    public = block(compose, "hydra-public")

    assert 'CLIENTS_HTTP_DISALLOW_PRIVATE_IP_RANGES: "true"' in public
    assert "PRIVATE_IP_EXCEPTION" not in compose
    assert "environment: &hydra-environment" in public
    assert "environment: *hydra-environment" in block(compose, "hydra-admin")


@pytest.fixture
def made(tmp_path: Path) -> Path:
    """A copy of the folder with a stand-in for docker beside it."""
    copy = tmp_path / "folder"
    shutil.copytree(CONNECTOR, copy, ignore=shutil.ignore_patterns("secrets", ".env"))
    stand_in(copy)
    return copy


def _set_up(folder: Path, **settings: str) -> tuple[str, str]:
    """What setup.sh says with ``settings`` over none of its own, and its
    calls of docker. It ends where it reads the first secret, which the
    stand-in makes none of."""
    given = {
        "MAILBOX_DEMO_PUBLIC_URL": "https://demo.example",
        "MAILBOX_VERSION": "1",
        "MAILBOX_DEMO_FILES": "",
        "MAILBOX_MCP_RIGHTS_SECONDS": "",
    }
    _, said, calls = run_script(folder, "setup.sh", settings=given | settings)
    return said, calls


@NEEDS_SH
@pytest.mark.parametrize(("given", "written"), [("", "60"), ("10", "10")])
def test_the_rights_interval_comes_from_the_environment(
    made: Path, given: str, written: str
) -> None:
    """setup.sh writes it to .env, so a compose run by hand later keeps
    it."""
    _set_up(made, MAILBOX_MCP_RIGHTS_SECONDS=given)

    settings = (made / ".env").read_text("utf-8").splitlines()
    assert f"MAILBOX_MCP_RIGHTS_SECONDS={written}" in settings
    assert ("MAILBOX_MCP_RIGHTS_SECONDS: ${MAILBOX_MCP_RIGHTS_SECONDS:-60}") in block(
        _compose(), "mailbox-mcp"
    )


@NEEDS_SH
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MAILBOX_MCP_RIGHTS_SECONDS", "0"),
        ("MAILBOX_MCP_RIGHTS_SECONDS", "10s"),
        ("MAILBOX_DEMO_FILES", "yes"),
    ],
)
def test_a_setting_it_cannot_take_is_refused_before_anything_goes(
    made: Path, name: str, value: str
) -> None:
    said, calls = _set_up(made, **{name: value})

    assert f"setup: {name} is " in said
    assert calls == ""
    assert not (made / ".env").exists()


def test_the_mails_with_large_files_come_on_request_alone() -> None:
    """Off unless MAILBOX_DEMO_FILES is 1, after the seed, and before the
    check that no mail leaves the mail server."""
    setup = _setup()
    step = re.search(
        r'^if \[ "\$files" = 1 \]; then\n    .* /env/connector\.py files\nfi$',
        setup,
        re.M,
    )

    assert "files=${MAILBOX_DEMO_FILES:-0}" in setup
    assert step and setup.count("/env/connector.py files") == 1
    assert setup.index("/env/demo.py seed") < step.start()
    assert step.start() < setup.index("/env/inside.py")


@pytest.fixture
def connector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """connector.py as a module, beside the scripts it is mounted with."""
    mounted = mounts(CONNECTOR)
    for name, source in mounted.items():
        shutil.copy(CONNECTOR / source, tmp_path / f"{name}.py")
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    for line in ("MAIL_DOMAIN: demo.test", "MAIL_ACCOUNTS: anna ben"):
        assert line in _compose()
        monkeypatch.setenv(*line.split(": "))
    yield importlib.import_module("connector")
    for name in mounted:
        sys.modules.pop(name, None)


def test_the_files_go_up_to_what_the_mcp_server_hands_over(connector: Any) -> None:
    """The largest but one is the bound of get_attachment with as_file,
    the last one byte more, so a run shows both sides of it."""
    mails = connector.file_mail("ben@demo.test", "anna@demo.test")
    files = [next(mail.iter_attachments()).get_content() for mail in mails]

    assert [len(file) for file in files] == list(connector.FILES.values())
    assert [len(file) for file in files[-2:]] == [FILE_BYTES, FILE_BYTES + 1]
    for mail in mails:
        size = len(mail.as_bytes().replace(b"\n", b"\r\n"))
        assert size < min(mail_sizes.MESSAGE_BYTES, APPEND_BYTES), mail["Subject"]


def test_a_file_of_the_demo_is_a_pdf_that_opens(connector: Any) -> None:
    """A client that refuses one refuses its size, not its type."""
    made = connector.pdf("Invented", 100_000)

    assert len(made) == 100_000
    assert made == connector.pdf("Invented", 100_000)
    pages = pdf.render(made, 1, 1)
    assert pages.total == 1


class _Secure(BaseHTTPRequestHandler):
    """Sets a Secure cookie, as the service does behind a public https
    address, and answers with the cookies it was sent."""

    def do_GET(self) -> None:
        said = self.headers.get("Cookie", "none").encode()
        self.send_response(200)
        self.send_header("Set-Cookie", "session=kept; Secure; HttpOnly; Path=/ui")
        self.send_header("Content-Length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

    def log_message(self, *_: object) -> None:
        return None


def test_the_setup_stays_signed_in_behind_a_public_https_address(
    connector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service marks its cookies Secure there, and the setup reaches
    it over http, on the network of the containers."""
    server = HTTPServer(("127.0.0.1", 0), _Secure)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(connector.prepare, "SERVICE", address)
    try:
        ui = connector.prepare.Ui()
        assert ui.get("/ui/login") == "none"
        assert ui.get("/ui/password") == "session=kept"
    finally:
        server.shutdown()
        server.server_close()
