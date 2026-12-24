"""containers/production/mailbox-service-with-mcp-connector: Mailbox in
operation with connected apps. Its ports, its networks, the settings it
names, Hydra's lifetimes, the routes of its Caddyfile, a setup that
prints no secret, and its live check on 127.0.0.1 alone."""

from __future__ import annotations

import importlib.util
import ipaddress
import itertools
import re
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from benethos_mailbox_mcp.programs.oauth import OAuthSettings as McpSettings
from benethos_mailbox_service.config import Settings as ServiceSettings

from .compose_helpers import (
    CONTAINERS,
    QUIET,
    around_role,
    block,
    entries,
    environment,
    guard,
    internal,
    made_again,
    neighbours,
    networks_of,
    ports_elsewhere,
    published,
    services,
    statements,
)
from .repository_helpers import repository_files

FOLDER = CONTAINERS / "production/mailbox-service-with-mcp-connector"
OTHER = CONTAINERS / "production/mailbox-service"
PATH = "/mcp/connector"
# What the setup makes and keeps to itself.
SECRETS = ("$role", "$dsn")


def _compose() -> str:
    return (FOLDER / "compose.yaml").read_text("utf-8")


def _services() -> list[str]:
    return list(services(_compose()))


def _block(service: str) -> str:
    return block(_compose(), service)


def _environment(service: str) -> dict[str, str]:
    return environment(_compose(), service)


def test_the_template_of_an_instance_is_the_other_folders() -> None:
    """Further instances are added the same way in both folders."""
    mine = (FOLDER / "mcp.yaml").read_text("utf-8")
    assert mine == (OTHER / "mcp.yaml").read_text("utf-8")


def test_only_caddy_and_the_service_publish_a_port() -> None:
    """Hydra's admin API, the databases and the MCP server have no port
    on the host. The service has one on the loopback address alone."""
    found = {
        service: published(_block(service) + "\n")
        for service in _services()
        if "ports:" in _block(service)
    }
    assert found == {
        "mailbox-service": ["127.0.0.1:${MAILBOX_SERVICE_HOST_PORT:-8080}:8080"],
        "caddy": ["80:80", "443:443", "443:443/udp"],
    }
    assert "4445" not in "".join(published(_compose()))


def test_the_two_production_folders_are_alternatives_on_a_host() -> None:
    """Both take the ports 80, 443 and the service's port. The README
    says a host runs one of them."""
    mine = set(published(_compose()))
    other = set(published((OTHER / "compose.yaml").read_text("utf-8")))
    assert mine == other
    readme = (FOLDER / "README.md").read_text("utf-8")
    assert "The two folders are alternatives" in readme


@pytest.mark.parametrize(
    "service",
    [
        "postgres",
        "hydra-postgres",
        "hydra-migrate",
        "hydra-public",
        "hydra-admin",
        "hydra-janitor",
        "mcp-connector",
    ],
)
def test_what_needs_no_way_out_has_none(service: str) -> None:
    joined, _ = networks_of(_compose(), service)
    assert joined
    for network in joined:
        assert internal(_compose(), network), (service, network)


def test_caddy_and_the_service_meet_on_one_network_alone() -> None:
    """The service believes Caddy's fixed address on that network. On a
    second shared network Caddy's requests could come from another."""
    caddy, _ = networks_of(_compose(), "caddy")
    service, _ = networks_of(_compose(), "mailbox-service")
    assert set(caddy) & set(service) == {"mailbox"}
    address = re.search(r"ipv4_address: (\S+)", _block("caddy"))
    assert address
    assert _environment("mailbox-service")["MAILBOX_SERVICE_FORWARDED_ALLOW_IPS"] == (
        address.group(1)
    )


def test_every_setting_it_names_is_read() -> None:
    """A misspelt name would be dropped without a word."""
    service = {
        f"MAILBOX_SERVICE_{name.upper()}" for name in ServiceSettings.model_fields
    }
    mcp = {f"MAILBOX_MCP_{name.upper()}" for name in McpSettings.model_fields}
    client = {"MAILBOX_SERVICE_URL", "MAILBOX_SERVICE_ALLOW_HTTP"}
    named = set(_environment("mailbox-service")) | set(
        re.findall(
            r"^# (MAILBOX_SERVICE_[A-Z_]+)=",
            (FOLDER / "service.env.example").read_text("utf-8"),
            re.M,
        )
    )
    assert named <= service, named - service
    instance = set(_environment("mcp-connector"))
    assert instance <= mcp | client, instance - mcp - client


def test_hydra_and_its_janitor_read_the_same_lifetimes_by_name() -> None:
    block = re.search(
        r"^x-hydra-lifetimes: &hydra-lifetimes\n((?:  .+\n)+)", _compose(), re.M
    )
    assert block
    lifetimes = dict(line.strip().split(": ") for line in block.group(1).splitlines())
    assert lifetimes == {"TTL_ACCESS_TOKEN": "1h", "TTL_REFRESH_TOKEN": "720h"}
    for service in ("hydra-public", "hydra-janitor"):
        assert "<<: *hydra-lifetimes" in _block(service), service
    assert "environment: *hydra-environment" in _block("hydra-admin")
    assert "profiles: [janitor]" in _block("hydra-janitor")


def test_hydra_asks_no_address_of_the_inner_network() -> None:
    """Anyone may register, and a registration may name addresses Hydra
    asks itself. Both its containers run with the same settings."""
    public = _block("hydra-public")
    assert 'CLIENTS_HTTP_DISALLOW_PRIVATE_IP_RANGES: "true"' in public
    assert "PRIVATE_IP_EXCEPTION" not in _compose()
    assert "environment: &hydra-environment" in public
    assert "environment: *hydra-environment" in _block("hydra-admin")


def test_the_instance_the_caddyfile_routes_is_the_one_the_service_takes() -> None:
    instance = _environment("mcp-connector")
    assert 'command: ["oauth"]' in _block("mcp-connector")
    assert "MAILBOX_MCP_CALLERS" not in instance
    assert instance["MAILBOX_MCP_PATH"] == PATH
    assert instance["MAILBOX_MCP_PUBLIC_URL"].endswith(PATH)
    resources = _environment("mailbox-service")["MAILBOX_SERVICE_CONNECT_RESOURCES"]
    assert resources == f'["https://${{MAILBOX_DOMAIN}}{PATH}"]'
    caddy = (FOLDER / "Caddyfile").read_text("utf-8")
    routed = re.search(r"^\s*@mcp-connector path (.+)$", caddy, re.M)
    assert routed
    assert set(routed.group(1).split()) == {
        PATH,
        f"{PATH}/*",
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/*",
    }
    assert "reverse_proxy mcp-connector:8000" in caddy


def test_the_caddyfile_routes_hydras_public_paths_and_not_its_admin_api() -> None:
    caddy = (FOLDER / "Caddyfile").read_text("utf-8")
    routed = re.search(r"^\s*@hydra path (.+)$", caddy, re.M)
    assert routed
    assert set(routed.group(1).split()) == {
        "/oauth2/*",
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
        "/.well-known/jwks.json",
        "/userinfo",
    }
    assert "reverse_proxy hydra-public:4444" in caddy
    assert "hydra-admin" not in caddy and "4445" not in caddy
    assert "/admin" not in caddy


@pytest.mark.parametrize("folder", [FOLDER, OTHER], ids=lambda f: f.name)
def test_the_update_takes_every_file_the_project_reads(folder: Path) -> None:
    """Without them a new version runs on the compose files of the old
    one, and a limit or a health check it brings never arrives."""
    shipped = {
        path.name
        for path in repository_files()
        if path.parent == folder
        and path.suffix != ".example"
        and path.name not in {"README.md", "setup.sh"}
    }
    assert {"compose.yaml", "mcp.yaml"} < shipped
    readme = (folder / "README.md").read_text("utf-8")
    [update] = re.findall(r"^An update takes (.+?) of the new$", readme, re.M)
    assert set(re.findall(r"`([^`]+)`", update)) == shipped


@pytest.mark.parametrize("folder", [FOLDER, OTHER], ids=lambda f: f.name)
def test_caddy_tells_a_browser_to_stay_on_https(folder: Path) -> None:
    """For this host alone: the folder owns one name, not the names
    beneath it."""
    caddy = (folder / "Caddyfile").read_text("utf-8")
    site = caddy.split("{$MAILBOX_DOMAIN} {", 1)[1]
    sent = re.findall(r"^\theader Strict-Transport-Security (.+)$", site, re.M)
    assert sent == ['"max-age=31536000"']


def test_a_request_to_hydra_is_64_kb_at_most() -> None:
    """The registration takes no credential and goes to Hydra past the
    service and its limits."""
    caddy = (FOLDER / "Caddyfile").read_text("utf-8")
    route = re.search(r"^\thandle @hydra \{\n(.*?)^\t\}", caddy, re.M | re.S)
    assert route
    assert re.search(r"request_body \{\s*max_size 64KB\s*\}", route.group(1))


def test_hydras_admin_api_is_reached_by_the_service_alone() -> None:
    """It accepts a sign-in and a consent for any user and asks for no
    credential. Beside the service only Hydra's own containers share a
    network with it, which hold its database's password anyway. Caddy
    and the MCP server do not."""
    assert neighbours(_compose(), "hydra-admin") == {
        "mailbox-service",
        "hydra-postgres",
        "hydra-migrate",
        "hydra-public",
        "hydra-janitor",
    }
    assert _environment("mailbox-service")["MAILBOX_SERVICE_CONNECT_ADMIN_URL"] == (
        "http://hydra-admin:4445"
    )


def printing(line: str) -> bool:
    """Whether a line of a script writes to the terminal: say, echo, or
    a printf whose output goes into no file and not to keep, the function
    that writes one."""
    if re.match(r"\s*(say|echo)\b", line):
        return True
    kept = ">" in line or re.search(r"\| keep \w+$", line) is not None
    return re.search(r"\bprintf\b", line) is not None and not kept


def test_the_setup_prints_no_secret() -> None:
    setup = (FOLDER / "setup.sh").read_text("utf-8")
    for line in setup.splitlines():
        if printing(line):
            assert not any(secret in line for secret in SECRETS), line


@pytest.mark.parametrize(
    ("line", "printed"),
    [
        ('    say "Making the role"', True),
        ("    printf '%s\\n' \"$role\"", True),
        ("    printf '%s' \"$role\" >secrets/database_password", False),
        ("    printf '%s' \"$role\" | keep database_password", False),
        ("    printf '%s' \"$role\" | cat", True),
        ("    role=$(password)", False),
    ],
)
def test_a_printf_into_a_file_alone_counts_as_quiet(line: str, printed: bool) -> None:
    assert printing(line) is printed


@pytest.mark.parametrize("role", ["mailbox", "hydra"])
def test_a_role_password_stands_in_no_log_of_its_database(role: str) -> None:
    script = (FOLDER / "setup.sh").read_text("utf-8")
    assert around_role(script, role) == ([*QUIET, guard(role)], "COMMIT;")
    database = "mailbox" if role == "mailbox" else "hydra"
    revoke = f"REVOKE CONNECT, TEMPORARY ON DATABASE {database} FROM PUBLIC;"
    assert revoke in statements(script)


def _subnets() -> dict[str, ipaddress.IPv4Network]:
    return {
        compose.relative_to(CONTAINERS).as_posix(): ipaddress.ip_network(subnet)
        for compose in sorted(CONTAINERS.rglob("compose*.yaml"))
        for subnet in re.findall(
            r"^\s*- subnet: (\S+)$", compose.read_text("utf-8"), re.M
        )
    }


def test_no_two_fixed_networks_meet() -> None:
    """A fixed address range of one compose file would keep another from
    starting on the same host."""
    found = _subnets()
    assert "production/mailbox-service-with-mcp-connector/compose.yaml" in found
    for (one, a), (other, b) in itertools.combinations(found.items(), 2):
        assert not a.overlaps(b), (one, other)


def test_the_mcp_server_has_no_way_out_until_the_operator_adds_one() -> None:
    """It fetches a file to attach from a URL, which needs one. The folder
    ships closed, and the README shows the network to add."""
    joined, _ = networks_of(_compose(), "mcp-connector")
    assert joined and all(internal(_compose(), name) for name in joined)
    assert "MAILBOX_MCP_RIGHTS_SECONDS" in _environment("mcp-connector")

    readme = (FOLDER / "README.md").read_text("utf-8")
    [override] = re.findall(r"```yaml\n(.*?)```", readme, re.S)
    added, _ = networks_of(override, "mcp-connector")
    assert added == list(entries(override, "networks"))
    assert not any(internal(override, name) for name in added)


def _live_check() -> ModuleType:
    """The module that sets the folder up for its live check,
    live/mailbox-mcp/mcp_common/production_folder.py, which needs the
    standard library alone."""
    path = CONTAINERS.parent / "live/mailbox-mcp/mcp_common/production_folder.py"
    spec = importlib.util.spec_from_file_location("production_folder", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_live_check_publishes_on_loopback_alone() -> None:
    """Whatever address the live check sets the folder up for, its
    override replaces both lists of ports with one on 127.0.0.1 each, so
    the check makes nothing reachable from outside."""
    check = _live_check()
    assert check.FOLDER == FOLDER.relative_to(CONTAINERS.parent).as_posix()
    assert check.OVERRIDE.count("ports: !override") == 2
    assert re.findall(r'- "([^"]+)"', check.OVERRIDE) == [
        f"127.0.0.1:{check.SERVICE_PORT}:8080",
        f"127.0.0.1:{check.CADDY_PORT}:443",
    ]


def test_the_live_check_meets_no_port_or_project_of_another_setup() -> None:
    check = _live_check()
    taken = ports_elsewhere(CONTAINERS / "no folder")
    assert not {check.CADDY_PORT, check.SERVICE_PORT} & set(taken)
    names = {
        found
        for compose in CONTAINERS.rglob("compose*.yaml")
        for found in re.findall(r"^name: (\S+)$", compose.read_text("utf-8"), re.M)
    }
    assert check.PROJECT not in names


def test_the_readme_backs_hydra_up_and_restores_it_as_the_live_check_does() -> None:
    """The live check measures Hydra's dump and its restore with these
    commands, and the README tells an operator the same."""
    check = _live_check()
    readme = (FOLDER / "README.md").read_text("utf-8").replace("\\\n  ", "")
    for step in (check.HYDRA_DUMP, check.HYDRA_STOP, check.HYDRA_RESTORE):
        assert f"docker compose {step}" in readme, step


class _Answers:
    """A Docker host that answers every script with a fixed text."""

    def __init__(self, text: str, code: int = 0) -> None:
        self.done = subprocess.CompletedProcess([], code, text.encode(), b"")
        self.scripts: list[str] = []

    def in_folder(self, script: str) -> subprocess.CompletedProcess[bytes]:
        self.scripts.append(script)
        return self.done


def test_the_live_check_names_what_the_setup_leaves_open() -> None:
    """The live check reads the modes of the setup's secrets on the host
    and names every path open to the group or others, but the folder
    Caddy reads through and a certificate authority."""
    check = _live_check()
    host = _Answers(
        "drwxr-xr-x 2 root root 80 Dec 20 12:14 ./secrets/tls\n"
        "-rw-r--r-- 1 root root 0 Dec 20 12:14 ./secrets/tls/ca.pem\n"
        "-rw-r--r-- 1 root root 0 Dec 20 12:14 ./secrets/a\n"
        "-rw-r----- 1 root root 0 Dec 20 12:14 ./setup.log\n"
    )
    assert check.open_to_others(host) == [
        ("-rw-r--r--", "secrets/a"),
        ("-rw-r-----", "setup.log"),
    ]
    assert "-perm /" not in host.scripts[0]
    assert "$" not in host.scripts[0]
    assert check.open_to_others(_Answers("")) == []


def test_a_host_that_could_not_tell_is_not_clean() -> None:
    check = _live_check()
    assert check.open_to_others(_Answers("", code=1)) is None


@pytest.mark.parametrize("readme", [FOLDER / "README.md", OTHER / "README.md"])
def test_the_readme_says_to_close_the_settings_of_the_service(readme: Path) -> None:
    """A setting in service.env can be a secret."""
    text = readme.read_text("utf-8")
    settings = text.split("\n## Settings\n", 1)[1].split("\n## ", 1)[0]
    assert "`chmod 600 service.env`" in settings


@pytest.mark.parametrize("folder", [FOLDER, OTHER], ids=lambda f: f.name)
def test_the_production_setup_lets_no_other_user_read_a_secret(folder: Path) -> None:
    """Every mode it sets on a file of secrets/ gives other users of the
    host no right. Caddy needs the folder secrets/tls open, inside
    secrets/, which is the owner's alone, and a CA is no secret."""
    script = (folder / "setup.sh").read_text("utf-8")
    modes = re.findall(r"chmod (\d{3}) (\S+)", script)
    secret = [(mode, path) for mode, path in modes if "secrets" in path]
    assert ("700", "secrets") in modes
    for mode, path in secret:
        if path != "secrets/tls" and not path.endswith("ca.pem"):
            assert mode.endswith("0"), (mode, path)


def test_the_role_password_stands_in_no_log_of_the_database() -> None:
    """setup.sh of production makes the role mailbox with a password. The
    statement runs in a transaction that logs none of its statements,
    also when it fails, so the server's log never holds the password."""
    script = (OTHER / "setup.sh").read_text("utf-8")
    assert around_role(script, "mailbox") == ([*QUIET, guard("mailbox")], "COMMIT;")


@pytest.mark.parametrize("folder", [FOLDER, OTHER], ids=lambda f: f.name)
def test_the_production_setup_runs_again_after_a_stop(folder: Path) -> None:
    """A run stopped after it made a role and before it wrote the
    role's password file enters the same step again. Nothing it makes
    there may fail for being there."""
    script = (folder / "setup.sh").read_text("utf-8")
    assert "CREATE ROLE" in script
    assert made_again(script) == []
