"""The folders of containers/ as their documents and other folders
expect them: host ports that do not meet, the files a README tells to
download, and the security test with no way out."""

from __future__ import annotations

import importlib.util
import itertools
import json
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service.data.models.batch import MessageBatch

from .content_helpers import ADDRESS
from .repository_helpers import ROOT

CONTAINERS = ROOT / "containers"
# The agents' folders a host may run side by side.
AGENT_FOLDERS = (
    "development/mailbox-agents",
    "production/mailbox-agents",
    "live/mailbox-agents",
)
# A published port on the loopback address, given or with a default.
PUBLISHED = re.compile(r'"127\.0\.0\.1:(?:\$\{([A-Z_]+):-(\d+)\}|(\d+)):\d+"')
SETTING = re.compile(r"^([A-Z_]+)=(\d+)$", re.M)


def _host_ports(folder: str) -> set[int]:
    """The host ports the compose files of ``folder`` publish, as its
    example settings set them where they name the port."""
    place = CONTAINERS / folder
    example = place / ".env.example"
    given: dict[str, str] = {}
    if example.is_file():
        given = dict(SETTING.findall(example.read_text("utf-8")))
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


def test_the_production_readme_downloads_every_file_of_its_folder() -> None:
    """The loop of "Get the folder" names the files of the folder as git
    keeps them, no more and no fewer."""
    folder = "containers/production/mailbox-service"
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


def _blocks(text: str, indent: int) -> dict[str, list[str]]:
    """The entries of a mapping at ``indent`` spaces, each with the lines
    below it, as compose writes services and networks."""
    found: dict[str, list[str]] = {}
    name = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if depth < indent:
            name = None
        elif depth == indent and stripped.endswith(":"):
            name = stripped[:-1]
            found[name] = []
        elif name is not None:
            found[name].append(stripped)
    return found


def _top(text: str, key: str) -> str:
    """The lines of a top-level key of a compose file."""
    found = re.search(rf"^{key}:\n(.*?)(?=^\S|\Z)", text, re.M | re.S)
    assert found, f"no {key}"
    return found.group(1)


# The options that leave an internal bridge no address on the host.
ISOLATED = (
    "com.docker.network.bridge.gateway_mode_ipv4: isolated",
    "com.docker.network.bridge.gateway_mode_ipv6: isolated",
)


def _closed(text: str) -> None:
    """No port, no network with a way out or with an address on the host,
    no service on the default network compose would make."""
    assert not re.search(r"^\s+(ports|expose):", text, re.M), "a port"
    networks = _blocks(_top(text, "networks"), 2)
    assert networks, "no network"
    open_ = [name for name, lines in networks.items() if "internal: true" not in lines]
    assert not open_, f"not internal: {open_}"
    hosted = [
        name
        for name, lines in networks.items()
        if not all(option in lines for option in ISOLATED)
    ]
    assert not hosted, f"an address on the host: {hosted}"
    for name, lines in _blocks(_top(text, "services"), 2).items():
        modes = [line for line in lines if line.startswith("network_mode:")]
        assert modes in ([], ["network_mode: none"]), name
        assert "networks:" in lines or modes, f"{name} would get the default network"


def test_the_security_test_has_no_way_out() -> None:
    """The instance of the security test is attacked on purpose: its
    compose file publishes no port, every network it makes is internal
    with no address on the host, and each service is on such a network or
    on none at all."""
    text = (CONTAINERS / "pentest/mailbox-service/compose.yaml").read_text("utf-8")
    services = _blocks(_top(text, "services"), 2)
    assert {"stalwart", "mailbox-service", "zap", "nuclei", "schemathesis"} <= set(
        services
    )
    _closed(text)


PENTEST = CONTAINERS / "pentest/mailbox-service"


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


def test_the_rights_check_sends_what_passes_and_expects_what_is_answered() -> None:
    """A batch body passes the service's model, so the answer is the
    right's. The poll of a sign-in with a code answers 400 to every caller
    for an unknown one, its start 403 to a caller without the right."""
    rights = _load("rights")
    document = json.loads(
        (ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8")
    )
    small = rights.Caller({}, "acc_mine", "acc_other", frozenset(), frozenset(), {})
    found = {operation.name: operation for operation in rights.operations(document)}

    batch = rights.body(found["batch_messages"], small)
    MessageBatch.model_validate(batch)
    assert batch["changes"] == {"starred": False}
    assert ("small", "acc_mine", 400) in rights.ways(found["poll_device_oauth"], small)
    assert ("small", "acc_mine", 403) in rights.ways(found["start_device_oauth"], small)
    assert rights.body(found["start_device_oauth"], small) == {}


def _load(name: str) -> Any:
    """A script of the security test as a module."""
    spec = importlib.util.spec_from_file_location(name, PENTEST / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# What a deleting operation and the others of the list get for a path.
INVENTED = "pentest-none"
# The operations besides the deleting ones that would take away what the
# scan reads: a user disabled, the rights of a role replaced.
TAKING_AWAY = frozenset({"update_user", "replace_role"})


def test_the_security_test_keeps_invented_ids_where_a_scan_would_delete() -> None:
    """schemathesis.toml names every deleting operation of the API, and
    those that disable a user or replace a role, each with an invented id
    for every part of its path, and nothing else. A new deleting
    operation fails here until it is listed."""
    document = json.loads(
        (ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8")
    )
    expected = {
        f"{method.upper()} {path}": set(re.findall(r"\{(\w+)\}", path))
        for path, item in document["paths"].items()
        for method, operation in item.items()
        if method == "delete" or operation.get("operationId") in TAKING_AWAY
    }
    settings = tomllib.loads((PENTEST / "schemathesis.toml").read_text("utf-8"))

    listed = {
        entry["include-name"]: entry["parameters"] for entry in settings["operations"]
    }
    assert set(listed) == set(expected)
    for name, parameters in listed.items():
        assert parameters == {f"path.{part}": INVENTED for part in expected[name]}, name


def _seeded() -> dict[str, Any]:
    """ids.json as seed.py writes it, with invented values."""
    names = "admin small draft webhook message folder attached attachment thread"
    names += " job link role other other_token"
    return {name: f"id-{name}" for name in names.split()} | {
        "accounts": {"scan1": "id-scan1", "scan2": "id-scan2"}
    }


def test_the_security_test_hands_the_ids_to_schemathesis() -> None:
    """ids.py adds the ids as the values of all path parameters, small's
    own user to small and the second user to the administrator, the
    account scan2 to the administrator's change of an account, and leaves
    the listed operations their invented ids."""
    ids = _load("ids")
    base = (PENTEST / "schemathesis.toml").read_text("utf-8")

    small = tomllib.loads(ids.settings(base, _seeded(), "small"))
    admin = tomllib.loads(ids.settings(base, _seeded(), "admin"))

    assert small["parameters"]["path.account_id"] == "id-scan1"
    assert small["parameters"]["path.message_id"] == "id-attached"
    assert small["parameters"]["path.user_id"] == "id-small"
    assert "path.token_id" not in small["parameters"]
    assert admin["parameters"]["path.user_id"] == "id-other"
    assert admin["parameters"]["path.token_id"] == "id-other_token"
    by_name = {
        entry["include-name"]: entry["parameters"] for entry in admin["operations"]
    }
    assert by_name["PATCH /v1/accounts/{account_id}"] == {"path.account_id": "id-scan2"}
    assert by_name["DELETE /v1/accounts/{account_id}"] == {"path.account_id": INVENTED}
    assert small["headers"] == admin["headers"] == tomllib.loads(base)["headers"]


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
        assert body.index("ids_for schemathesis schemathesis") < body.index(
            f"schemathesis {caller} "
        )
        assert f"/env/ids/{caller}.toml" in body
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
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./secrets/${PENTEST_INSTANCE}/schemathesis:/env/ids:ro" in compose
    assert "./ids.py:/env/ids.py:ro" in compose


def test_the_security_test_hands_zap_a_copy_with_the_ids() -> None:
    """ids.py writes the OpenAPI document with the administrator's ids in
    its paths and the change of an account on scan2. It leaves out every
    operation schemathesis.toml keeps on invented ids, and a part without
    an id keeps its template."""
    ids = _load("ids")
    document = json.loads(
        (ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8")
    )
    base = (PENTEST / "schemathesis.toml").read_text("utf-8")

    copy = ids.with_ids(document, _seeded(), base)

    def count(paths: dict[str, Any]) -> int:
        return sum(
            len([m for m in item if m in ids.METHODS]) for item in paths.values()
        )

    left_out = ids.left_out(base)
    assert count(copy["paths"]) == count(document["paths"]) - len(left_out)
    assert "delete" not in {m for item in copy["paths"].values() for m in item}
    assert set(copy["paths"]["/v1/accounts/id-scan2"]) == {"patch"}
    assert "get" in copy["paths"]["/v1/accounts/id-scan1"]
    assert "patch" not in copy["paths"]["/v1/users/id-other"]
    message = copy["paths"]["/v1/accounts/id-scan1/messages/id-attached"]["get"]
    assert not [p for p in message["parameters"] if p["in"] == "path"]
    assert "/v1/oauth/{provider}/device" in copy["paths"]
    assert not [path for path in copy["paths"] if "{account_id}" in path]
    assert document["paths"]["/v1/accounts/{account_id}"]


def test_the_security_test_runs_zap_on_the_copy_with_the_ids() -> None:
    """Both API scans of ZAP, on limits and on admin-ui, go through
    zap_api, which writes the copy first and hands ZAP the file and the
    service. ZAP reads that folder alone of the instance's secrets."""
    run = (PENTEST / "run.sh").read_text("utf-8")
    body = run[run.index("zap_api() {") :]
    body = body[: body.index("\n}\n")]

    assert run.count("zap-api-scan.py -t") == 1
    assert run.count('zap_api "$admin"') == 2
    assert body.index("ids_for openapi zap") < body.index("zap-api-scan.py")
    assert "-t ../ids/openapi-ids.json" in body and '-O "$target"' in body
    compose = (PENTEST / "compose.yaml").read_text("utf-8")
    assert "./secrets/${PENTEST_INSTANCE}/zap:/zap/ids:ro" in compose


def test_the_summary_counts_an_answer_for_its_operation() -> None:
    """summary.py finds the operation of a request in the OpenAPI
    document: a fixed part of a path before a parameter, the method as
    well, nothing for a path the API has not."""
    summary = _load("summary")
    document = json.loads(
        (ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8")
    )
    known = summary.operations(document)
    base = "http://mailbox-service:8080/v1/accounts/acc_1/messages"

    assert summary.operation_of("POST", f"{base}/batch", known) == (
        "POST /v1/accounts/{account_id}/messages/batch"
    )
    assert summary.operation_of("GET", f"{base}/m_1?x=1", known) == (
        "GET /v1/accounts/{account_id}/messages/{message_id}"
    )
    assert summary.operation_of("PUT", f"{base}/m_1", known) is None
    assert summary.operation_of("GET", f"{base}/m_1/nothing", known) is None
    assert len({(verb, path) for verb, path, _ in known}) == len(known)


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


def test_after_the_limits_run_a_429_is_the_lock_that_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On limits the scans meant to trip the limits: the check after them
    takes 429 as the lock. The check before every scan does not."""
    prepare = _load("prepare")
    for name in ("admin", "small", "revoked"):
        (tmp_path / f"token-{name}").write_text(name, encoding="utf-8")
    monkeypatch.setattr(prepare, "SECRETS", tmp_path)
    monkeypatch.setattr(prepare, "wait_for", lambda url: None)
    monkeypatch.setattr(prepare, "status", lambda path, token: 429)

    prepare.after_limits()
    assert "WRONG" not in capsys.readouterr().err
    with pytest.raises(SystemExit, match="answers not as expected"):
        prepare.check()
    run = (PENTEST / "run.sh").read_text("utf-8")
    limits = run[run.index("scan_limits() {") :]
    assert "/env/prepare.py after-limits" in limits[: limits.index("\n}\n")]


# schemathesis 4.35's output, as its output.py and failures.py write it.
OUTPUT = """
=================================== FAILURES ===================================
_______________________________ POST /v1/users ________________________________
1. Test Case ID: abc

- ST302 Created resource not found

    The API returned `404 Not Found` for a resource that was just created.

    Created with      : `POST /v1/users`
    Not available with: `DELETE /v1/users/{user_id}`

_______________________________ POST /v1/roles ________________________________
1. Test Case ID: def

- ST302 Created resource not found

    Created with      : `POST /v1/roles`
    Not available with: `GET /v1/roles/{role_id}`

______________________________ GET /v1/sends ______________________________
1. Test Case ID: ghi

- ST201 Schema-violating request accepted
"""


def test_the_summary_names_a_created_record_the_invented_ids_hide_apart() -> None:
    """ST302 on an operation schemathesis.toml keeps on invented ids is the
    test's own doing. ST302 elsewhere and every other kind stay failures."""
    summary = _load("summary")
    summary.SETTINGS = PENTEST / "schemathesis.toml"
    kept = summary.invented()
    assert "DELETE /v1/users/{user_id}" in kept
    assert "GET /v1/roles/{role_id}" not in kept

    lines = summary.failures(OUTPUT, kept)
    assert lines[0] == "    failures named in its output: 2"
    assert any("POST /v1/roles" in line for line in lines[1:3])
    assert any("GET /v1/sends" in line for line in lines[1:3])
    assert lines[3] == "    by the invented ids of this test, ST302 alone: 1"
    assert "POST /v1/users" in lines[4]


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


def test_the_role_password_stands_in_no_log_of_the_database() -> None:
    """setup.sh of production makes the role mailbox with a password. The
    statement runs in a transaction that logs none of its statements,
    also when it fails, so the server's log never holds the password."""
    script = (CONTAINERS / "production/mailbox-service/setup.sh").read_text("utf-8")
    sql = re.findall(r'^\s*"([^"]*;)" \\$', script, re.M)
    create = next(i for i, line in enumerate(sql) if "CREATE ROLE mailbox" in line)
    begin = max(i for i, line in enumerate(sql[:create]) if line == "BEGIN;")
    assert sql[begin + 1 : create] == [
        "SET LOCAL log_statement = 'none';",
        "SET LOCAL log_min_duration_statement = -1;",
        "SET LOCAL log_min_error_statement = 'panic';",
    ]
    assert sql[create + 1] == "COMMIT;"
