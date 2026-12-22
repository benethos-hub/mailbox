"""The folders of containers/ as their documents and other folders
expect them: host ports that do not meet, the files a README tells to
download, and the security test with no way out."""

from __future__ import annotations

import importlib.util
import itertools
import re
import subprocess
import sys

import pytest

from .compose_helpers import (
    CONTAINERS,
    QUIET,
    around_role,
    entries,
    example_settings,
    guard,
    joined,
    made_again,
    services,
)
from .content_helpers import ADDRESS
from .demo_helpers import imports
from .repository_helpers import ROOT

# The agents' folders a host may run side by side.
AGENT_FOLDERS = (
    "development/mailbox-agents",
    "production/mailbox-agents",
    "live/mailbox-agents",
)
# A published port on the loopback address, given or with a default.
PUBLISHED = re.compile(r'"127\.0\.0\.1:(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+"')


def _host_ports(folder: str) -> set[int]:
    """The host ports the compose files of ``folder`` publish, as its
    example settings set them where they name the port."""
    place = CONTAINERS / folder
    given = example_settings(place)
    ports: set[int] = set()
    for compose in place.glob("compose*.yaml"):
        for name, default, fixed in PUBLISHED.findall(compose.read_text("utf-8")):
            ports.add(int(fixed or given.get(name, default)))
    return ports


def test_the_agents_folders_publish_ports_apart() -> None:
    """Development, production and the live setup on one host: no port
    of one is a port of another."""
    found = {folder: _host_ports(folder) for folder in AGENT_FOLDERS}
    assert all(found.values()), found
    for one, other in itertools.combinations(AGENT_FOLDERS, 2):
        assert not found[one] & found[other], (one, other, found[one] & found[other])


# The folders with compose files the step of ci.yml that checks them
# leaves out, and why.
NOT_IN_THE_CI_LOOP = {
    # Their own step of ci.yml checks them, with every agent's profile.
    "development/mailbox-agents": "the agents' step",
    "production/mailbox-agents": "the agents' step",
    # Its name and every mount need the instance its scripts set, and
    # test_the_security_test_has_no_way_out holds it to no port at all.
    "pentest/mailbox-service": "no port at all",
}


def test_the_ci_checks_the_compose_file_of_every_folder() -> None:
    """The step that checks the compose files is a loop over named
    folders. A new folder is checked once it joins that loop."""
    ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
    loop = re.search(r"for folder in (.*?); do", ci, re.S)
    assert loop, "no loop over the folders"
    checked = set(loop.group(1).replace("\\", " ").split())
    agents = set(re.findall(r"-f containers/(\S+)/compose\.yaml", ci))
    assert agents == {"development/mailbox-agents", "production/mailbox-agents"}
    found = {
        compose.parent.relative_to(CONTAINERS).as_posix()
        for compose in CONTAINERS.rglob("compose*.yaml")
    }
    assert checked | set(NOT_IN_THE_CI_LOOP) == found
    assert not checked & set(NOT_IN_THE_CI_LOOP)


@pytest.mark.parametrize(
    "folder",
    [
        "containers/production/mailbox-service",
        "containers/production/mailbox-service-with-mcp-connector",
    ],
)
def test_the_production_readme_downloads_every_file_of_its_folder(
    folder: str,
) -> None:
    """The loop of "Get the folder" names the files of the folder as git
    keeps them, no more and no fewer."""
    readme = (ROOT / folder / "README.md").read_text("utf-8")
    found = re.search(r"^for file in (.*?); do$", readme, re.M | re.S)
    assert found, "the README has no loop over its files"
    named = set(found.group(1).replace("\\", " ").split())
    kept = subprocess.run(
        ["git", "ls-files", folder],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert named == {path.removeprefix(f"{folder}/") for path in kept}


# The options that leave an internal bridge no address on the host.
ISOLATED = (
    "com.docker.network.bridge.gateway_mode_ipv4: isolated",
    "com.docker.network.bridge.gateway_mode_ipv6: isolated",
)


def _stripped(found: dict[str, list[str]]) -> dict[str, list[str]]:
    return {name: [line.strip() for line in lines] for name, lines in found.items()}


def _closed(text: str) -> None:
    """No port, no network with a way out or with an address on the host,
    no service on the default network compose would make."""
    assert not re.search(r"^\s+(ports|expose):", text, re.M), "a port"
    networks = _stripped(entries(text, "networks"))
    assert networks, "no network"
    open_ = [name for name, lines in networks.items() if "internal: true" not in lines]
    assert not open_, f"not internal: {open_}"
    hosted = [
        name
        for name, lines in networks.items()
        if not all(option in lines for option in ISOLATED)
    ]
    assert not hosted, f"an address on the host: {hosted}"
    for name, lines in _stripped(services(text)).items():
        modes = [line for line in lines if line.startswith("network_mode:")]
        assert modes in ([], ["network_mode: none"]), name
        assert "networks:" in lines or modes, f"{name} would get the default network"
    for name, names in joined(text).items():
        unknown = [network for network in names if network not in networks]
        assert not unknown, f"{name} joins a network the file does not make: {unknown}"


def test_the_security_test_has_no_way_out() -> None:
    """The instance of the security test is attacked on purpose: its
    compose file publishes no port, every network it makes is internal
    with no address on the host, and each service is on such a network or
    on none at all."""
    text = (CONTAINERS / "pentest/mailbox-service/compose.yaml").read_text("utf-8")
    assert {"stalwart", "mailbox-service", "zap", "nuclei", "schemathesis"} <= set(
        services(text)
    )
    _closed(text)


@pytest.mark.parametrize("joined", ["default", "outside"])
def test_the_check_of_no_way_out_refuses_a_network_the_file_does_not_make(
    joined: str,
) -> None:
    """Compose makes the network default by itself, and one marked
    external comes from elsewhere: neither is declared internal here."""
    text = (CONTAINERS / "pentest/mailbox-service/compose.yaml").read_text("utf-8")
    opened = text.replace(
        "    networks:\n      - scan\n",
        f"    networks:\n      - scan\n      - {joined}\n",
        1,
    )
    assert opened != text
    with pytest.raises(AssertionError, match=joined):
        _closed(opened)


PENTEST = CONTAINERS / "pentest/mailbox-service"


def test_the_check_of_mail_inside_knows_the_answer_of_the_service() -> None:
    """inside.py takes a send as refused by the sentence the service
    answers with. Should the service word it otherwise, every setup.sh and
    run.sh would fail, with the cause hidden."""
    inside = (PENTEST / "inside.py").read_text("utf-8")
    sentence = re.search(r'code == 400 and "([^"]+)" in text', inside)
    assert sentence
    service = ROOT / "packages/mailbox-service/src/benethos_mailbox_service"
    answer = (service / "data/protocols/smtp.py").read_text("utf-8")
    assert f'"the mail server {sentence.group(1)}: "' in answer


def test_every_module_a_script_of_the_security_test_imports_is_mounted() -> None:
    """The scripts run from /env of the tools container, standard library
    only, beside what they import of their own: a sibling of their folder,
    or the invented mail. Each such module is mounted at /env as well."""
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    mounted = set(re.findall(r":/env/(\w+)\.py:ro", compose))
    assert "summary" in mounted and "seed" in mounted
    for name in sorted(mounted):
        if not (PENTEST / f"{name}.py").exists():
            continue
        standard = set(sys.stdlib_module_names) | {"__future__"}
        own = imports(PENTEST, f"{name}.py") - standard
        assert own <= mounted, f"{name}.py imports {sorted(own - mounted)}"


def test_the_security_test_checks_its_mail_stays_inside() -> None:
    """No mail of the test may reach a real address: setup.sh and run.sh
    run inside.sh for every instance, setup.sh after the seed and run.sh
    beside closed.sh before any scan, and inside.sh removes an instance
    whose check fails."""
    setup = (PENTEST / "setup.sh").read_text("utf-8")
    run = (PENTEST / "run.sh").read_text("utf-8")
    inside = (PENTEST / "inside.sh").read_text("utf-8")
    called = 'sh "$here/inside.sh"'

    assert setup.index("/env/seed.py") < setup.index(called)
    assert run.index('sh "$here/closed.sh"') < run.index(called)
    assert run.index(called) < run.index("stamp=")
    assert "/env/inside.py" in inside and "down --volumes" in inside
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./inside.py:/env/inside.py:ro" in compose
    prepare = (PENTEST / "prepare.py").read_text("utf-8")
    assert '"singleton": {"allowRelaying": {"match": {}, "else": "false"}}' in prepare


def test_the_security_test_names_its_own_addresses_alone() -> None:
    """Every address in the scripts of the security test is on its own
    domain, pentest.test, but the one recipient inside.py proves Stalwart
    refuses, on a domain reserved for examples. tests/test_repo_content.py
    lets any reserved domain pass. Here a recipient on another reserved
    domain fails as well, as one the test would write to by mistake."""
    found = {
        (path.name, match.group(0))
        for path in sorted(PENTEST.iterdir())
        if path.suffix in {".py", ".sh", ".yaml", ".toml"}
        for match in ADDRESS.finditer(path.read_text("utf-8"))
        if match.group(2).lower() != "pentest.test"
    }

    assert found == {("inside.py", "someone@example.org")}


def test_the_security_test_checks_the_rights_before_the_scans() -> None:
    """run.sh runs rights.py on the instance reader with the limits off
    and before its scans, and an answer that differs fails the run."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    reader = run[run.index("scan_reader() {") :]
    reader = reader[: reader.index("\n}\n")]
    finish = run[run.index("finish() {") :]

    assert reader.index("unlimited") < reader.index("/env/rights.py")
    assert reader.index("/env/rights.py") < reader.index("schemathesis none")
    assert 'failed_at_end="the rights check"' in finish
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./rights.py:/env/rights.py:ro" in compose


def test_the_security_test_runs_schemathesis_with_the_ids() -> None:
    """run.sh writes the settings with ids.py before schemathesis runs as
    small on reader and as the administrator on admin-api, and hands each
    its file. The container of schemathesis reads that folder alone of
    the instance's secrets. ids.py writes it for root alone, and run.sh
    hands it to the user of the scanner's image."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    for function, caller in (("scan_reader", "small"), ("scan_admin_api", "admin")):
        body = run[run.index(f"{function}() {{") :]
        body = body[: body.index("\n}\n")]
        assert body.index("if schemathesis_ready ") < body.index(
            f"schemathesis {caller} "
        )
        assert f"/env/ids/{caller}.toml" in body
    ready = run[run.index("schemathesis_ready() {") :]
    assert "ids_for schemathesis schemathesis" in ready[: ready.index("\n}\n")]
    handing = run[run.index("ids_for() {") :]
    handing = handing[: handing.index("\n}\n")]
    assert '/env/ids.py "$1"' in handing
    assert 'chown -R 1000:1000 "$instance_secrets/$2"' in handing
    modes = re.findall(
        r"os\.chmod\([^,]+, (0o\d+)\)", (PENTEST / "ids.py").read_text("utf-8")
    )
    assert modes and set(modes) <= {"0o700", "0o600"}
    limits = run[run.index("scan_limits() {") :]
    assert "/env/ids/" not in limits[: limits.index("\n}\n")]
    # Every caller reads the copy of the document ids.py writes on every
    # instance, since the service gives it to a token alone.
    runs = run[run.index("schemathesis() {") :]
    runs = runs[: runs.index("\n}\n")]
    assert '/env/ids/openapi.json -u "$target"' in runs
    assert "$target/openapi.json" not in run
    for function in ("scan_limits", "scan_reader", "scan_admin_api"):
        body = run[run.index(f"{function}() {{") :]
        body = body[: body.index("\n}\n")]
        assert body.index("if schemathesis_ready ") < body.index(
            "schemathesis none " if "none" in body else "schemathesis admin "
        )
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./secrets/${PENTEST_INSTANCE}/schemathesis:/env/ids:ro" in compose
    assert "./ids.py:/env/ids.py:ro" in compose


def test_the_security_test_runs_zap_on_the_copy_with_the_ids() -> None:
    """Both API scans of ZAP, on limits and on admin-zap, go through
    zap_api, which asks the administrator's token first, then writes the
    copy and hands ZAP the file and the service. ZAP reads that folder
    alone of the instance's secrets."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    body = run[run.index("zap_api() {") :]
    body = body[: body.index("\n}\n")]

    assert run.count("zap-api-scan.py -t") == 1
    assert run.count('zap_api "$admin"') == 2
    assert body.index("/env/prepare.py admin-token") < body.index("ids_for openapi zap")
    assert body.index("ids_for openapi zap") < body.index("zap-api-scan.py")
    assert "-t ../ids/openapi-ids.json" in body and '-O "$target"' in body
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./secrets/${PENTEST_INSTANCE}/zap:/zap/ids:ro" in compose


def test_zaps_api_scan_has_an_instance_of_its_own() -> None:
    """The scan of the UI with the administrator's session revokes tokens
    and removes accounts and users, so ZAP's API scan as the
    administrator runs on admin-zap, where nothing else spends the
    instance, and no scan follows the UI's on admin-ui."""
    instances = (PENTEST / "instances.sh").read_text("utf-8")
    names = re.search(r'^INSTANCES="([^"]+)"$', instances, re.MULTILINE)
    assert names is not None
    assert names.group(1).split() == [
        "limits",
        "reader",
        "admin-ui",
        "admin-zap",
        "admin-api",
    ]
    run = (PENTEST / "run.sh").read_text("utf-8")

    def body(function: str) -> str:
        found = run[run.index(f"{function}() {{") :]
        return found[: found.index("\n}\n")]

    ui = body("scan_admin_ui")
    assert "zap_ui full-ui-session" in ui and "zap_api" not in ui
    zap = body("scan_admin_zap")
    assert zap.index("unlimited") < zap.index('zap_api "$admin"')
    assert "zap_ui" not in zap and "schemathesis" not in zap
    assert "admin-zap) scan_admin_zap ;;" in run
    readme = (PENTEST / "README.md").read_text("utf-8")
    for name in names.group(1).split():
        assert f"| `{name}` |" in readme


def test_a_scan_that_did_not_run_fails_its_instance() -> None:
    """zap_api writes why it did not start ZAP into the report folder,
    returns without failing the instance's scans, and finish fails the
    instance on it, after the service's log is kept."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    zap = run[run.index("zap_api() {") :]
    zap = zap[: zap.index("\n}\n")]
    finish = run[run.index("finish() {") :]
    finish = finish[: finish.index("\n}\n")]

    assert 'zap/api-admin.did-not-run"' in zap and "return 0" in zap
    assert '"$ran"/zap/*.did-not-run' in finish
    assert 'failed_at_end="a scan that did not run"' in finish
    assert finish.index("service.log") < finish.index("*.did-not-run")


def test_the_security_test_checks_no_way_out_after_its_scans() -> None:
    """run.sh calls closed.sh once more when an instance's scans are done,
    before summary.py, writes the result into checks.txt for it, and fails
    the instance on a way out. closed.sh reads both gateway modes."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    finish = run[run.index("finish() {") :]
    finish = finish[: finish.index("\n}\n")]
    closed = (PENTEST / "closed.sh").read_text("utf-8")

    assert finish.index('sh "$here/closed.sh"') < finish.index("/env/summary.py")
    assert "no way out at the end" in finish and "A WAY OUT at the end" in finish
    assert "return 1" in finish
    assert finish.index("/env/inside.py queue") < finish.index('sh "$here/closed.sh"')
    assert 'failed_at_end="mail waiting for outside"' in finish
    assert finish.index("/env/summary.py") < finish.index("$compose stop")
    assert " down " not in finish
    assert "com.docker.network.bridge.gateway_mode_$mode" in closed
    assert "for mode in ipv4 ipv6" in closed


def _route(destination: str, gateway: str, mask: str) -> str:
    """A line of /proc/net/route, its addresses in hex as the kernel
    writes them."""
    return "\t".join(("eth0", destination, gateway, "0003", "0", "0", "0", mask))


# The routes of a container on 172.30.0.0/16: the header, the default
# route over 172.30.0.254 and the route of the subnet.
HEADER = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask"
DEFAULT = _route("00000000", "FE001EAC", "00000000")
SUBNET = _route("00001EAC", "00000000", "0000FFFF")


def test_the_check_of_no_way_out_tries_the_host_where_it_would_answer() -> None:
    """With an address on the host, it is the default gateway and the
    first address of the subnet. Isolated, the subnet alone."""
    spec = importlib.util.spec_from_file_location(
        "closed", CONTAINERS / "pentest/mailbox-service/closed.py"
    )
    assert spec and spec.loader
    closed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(closed)

    with_host = closed.near_host("\n".join((HEADER, DEFAULT, SUBNET)))
    assert with_host == ["172.30.0.254", "172.30.0.1"]
    assert closed.near_host("\n".join((HEADER, SUBNET))) == ["172.30.0.1"]
    assert closed.near_host("") == []


def test_the_check_of_no_way_out_tries_the_ports_of_mail() -> None:
    """A way out for mail alone would answer on SMTP, SMTPS or
    submission, so each public address is tried on them as well."""
    spec = importlib.util.spec_from_file_location(
        "closed", CONTAINERS / "pentest/mailbox-service/closed.py"
    )
    assert spec and spec.loader
    closed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(closed)

    assert set(closed.BY_NUMBER) == {
        (host, port) for host in ("1.1.1.1", "9.9.9.9") for port in (443, 25, 465, 587)
    }


def test_the_check_of_no_way_out_counts_a_name_that_resolves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lookup that leaves the network is a way out, though every
    connection fails."""
    spec = importlib.util.spec_from_file_location(
        "closed", CONTAINERS / "pentest/mailbox-service/closed.py"
    )
    assert spec and spec.loader
    closed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(closed)
    monkeypatch.setattr(closed, "reaches", lambda host, port: False)
    monkeypatch.setattr(closed, "answers", lambda host, port: False)
    monkeypatch.setattr(closed, "_known", set)
    monkeypatch.setattr(closed.socket, "getaddrinfo", lambda *args: [()])

    assert closed.main() == 1

    def unknown(*args: object) -> list[tuple[object, ...]]:
        raise closed.socket.gaierror("no such name")

    monkeypatch.setattr(closed.socket, "getaddrinfo", unknown)
    assert closed.main() == 0


@pytest.mark.parametrize(
    "folder",
    ["production/mailbox-service", "production/mailbox-service-with-mcp-connector"],
)
def test_the_production_setup_lets_no_other_user_read_a_secret(folder: str) -> None:
    """Every mode it sets on a file of secrets/ gives other users of the
    host no right. Caddy needs the folder secrets/tls open, inside
    secrets/, which is the owner's alone, and a CA is no secret."""
    script = (CONTAINERS / folder / "setup.sh").read_text("utf-8")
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
    script = (CONTAINERS / "production/mailbox-service/setup.sh").read_text("utf-8")
    assert around_role(script, "mailbox") == ([*QUIET, guard("mailbox")], "COMMIT;")


@pytest.mark.parametrize(
    "folder",
    ["production/mailbox-service", "production/mailbox-service-with-mcp-connector"],
)
def test_the_production_setup_runs_again_after_a_stop(folder: str) -> None:
    """A run stopped after it made a role and before it wrote the
    role's password file enters the same step again. Nothing it makes
    there may fail for being there."""
    script = (CONTAINERS / folder / "setup.sh").read_text("utf-8")
    assert "CREATE ROLE" in script
    assert made_again(script) == []


def test_a_worker_that_is_stopped_may_finish_its_message() -> None:
    """Every folder that runs a worker gives it the time of one call of the
    model, 120 seconds, and some: Docker kills it after 10 else."""
    folders = []
    for path in sorted(CONTAINERS.rglob("compose.yaml")):
        text = path.read_text("utf-8")
        if not re.search(r'command: \["worker"', text):
            continue
        folders.append(path.parent.relative_to(CONTAINERS).as_posix())
        [seconds] = re.findall(r"^  stop_grace_period: (\d+)s$", text, re.M)
        assert int(seconds) >= 130, path
    assert folders == ["development/mailbox-agents", "production/mailbox-agents"]
