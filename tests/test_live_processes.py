"""The processes the live checks start, without an account or a
container: what a developer has set stays out of them, a setting changed
between two runs reaches the service, and a script reaches the shell of
the Docker host whole. And what they remove, and which account they take
and sign in."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest

from benethos_mailbox_client import Folder

from .repository_helpers import ROOT, repository_files

LIVE = ROOT / "live"


@pytest.fixture
def processes(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """``live/common/processes.py``, with the programs of this environment
    on the path as ``uv run`` puts them there."""
    monkeypatch.syspath_prepend(str(LIVE))
    programs = str(Path(sys.executable).parent)
    monkeypatch.setenv("PATH", programs + os.pathsep + os.environ["PATH"])
    from common import processes as found

    yield found


def test_no_settings_file_of_the_developer_is_read(
    processes: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_ENV_FILE", "of-the-developer.env")
    monkeypatch.setenv("MAILBOX_MCP_ENV_FILE", "of-the-developer.env")
    monkeypatch.setenv("MAILBOX_SERVICE_TOKEN", "of-the-developer")

    service = processes.service_env(str(tmp_path), 1234)
    mcp = processes.mcp_env({"MAILBOX_MCP_PORT": "1"}, ("MAILBOX_SERVICE_TOKEN",))

    for path in (service["MAILBOX_SERVICE_ENV_FILE"], mcp["MAILBOX_MCP_ENV_FILE"]):
        assert Path(path).is_absolute() and Path(path).read_bytes() == b""
    assert "MAILBOX_SERVICE_TOKEN" not in mcp and mcp["MAILBOX_MCP_PORT"] == "1"


def test_a_process_that_does_not_start_says_its_last_line(processes: Any) -> None:
    script = "import sys; print('one\\nthe reason\\n', file=sys.stderr); sys.exit(2)"

    with pytest.raises(SystemExit, match="the server did not start: the reason"):
        processes.start(
            [sys.executable, "-c", script],
            dict(os.environ),
            "http://127.0.0.1:9/",
            "the server",
        )


def test_an_app_renewed_between_two_runs_reaches_the_service(
    processes: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service reads its settings from its database once it has
    started: the second run takes those of its environment over."""
    started: list[str] = []

    def start(command: list[str], env: dict[str, str], *_: Any, cwd: str) -> None:
        """In place of the service: what it takes at its first start."""
        started.append(command[1])
        taking = [command[0], "settings", "import"]
        subprocess.run(taking, env=env, cwd=cwd, check=True, capture_output=True)

    monkeypatch.setattr(processes, "start", start)
    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    from service_common.own_service import URL, OwnService

    own = OwnService(tmp_path / "live-gmail")

    def runs(client_id: str) -> str:
        prefix = "MAILBOX_SERVICE_OAUTH_GOOGLE_"
        app = {f"{prefix}CLIENT_ID": client_id, f"{prefix}CLIENT_SECRET": "invented"}
        env = own.env(prefix, app)
        processes.start_service(env, URL, init_keys=own.fresh)
        listed = subprocess.run(
            [processes.program("benethos-mailbox-service"), "settings", "list"],
            env={k: v for k, v in env.items() if not k.startswith(prefix)},
            cwd=processes.run_dir(env),
            capture_output=True,
            text=True,
            check=True,
        )
        return listed.stdout

    assert "client-a.example" in runs("client-a.example")
    second = runs("client-b.example")
    assert "client-b.example" in second and "client-a.example" not in second
    assert started == ["serve", "serve"]


# -- the shell of the Docker host --------------------------------------------------

# How a shell between this machine and the Docker host hands a command on.
SHELLS = {
    # Each word as it is.
    "words": "args = sys.argv[2:]",
    # Each word read once more, its own variables put in.
    "reads": """
quoted = ['"' + a.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"') + '"'
          for a in sys.argv[2:]]
quoted = [q.replace(chr(92) * 2 + '$', chr(92) + '$').replace(
          chr(92) * 2 + '`', chr(92) + '`') for q in quoted]
args = ['sh', '-c', ' '.join(quoted)]""",
    # The words joined by a blank, as ssh does.
    "joins": "args = ['sh', '-c', ' '.join(sys.argv[2:])]",
    # Nothing at all.
    "none": "sys.exit(0)",
}


def _folder() -> ModuleType:
    path = LIVE / "mailbox-mcp/mcp_common/production_folder.py"
    spec = importlib.util.spec_from_file_location("live_production_folder", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _shell(tmp_path: Path, kind: str) -> str:
    """The words of a shell that hands commands on as ``kind`` says, its
    home below ``tmp_path``."""
    script = tmp_path / "shell.py"
    script.write_text(
        "import os, subprocess, sys\n"
        "os.environ['HOME'] = sys.argv[1]\n"
        f"{SHELLS[kind]}\n"
        "sys.exit(subprocess.run(args).returncode)\n",
        encoding="utf-8",
    )
    words = [sys.executable, str(script), str(tmp_path)]
    return shlex.join(Path(word).as_posix() for word in words)


@pytest.mark.parametrize("kind", ["words", "reads", "joins"])
def test_a_script_reaches_the_docker_host_whole(tmp_path: Path, kind: str) -> None:
    folder = _folder()
    (tmp_path / folder.HOME_FOLDER).mkdir()
    (tmp_path / folder.HOME_FOLDER / "two words.txt").write_text("x", encoding="utf-8")

    host = folder.DockerHost(_shell(tmp_path, kind))

    assert folder.exists(host)
    assert host.run("exit 3").returncode == 3
    assert host.in_folder("ls").stdout.strip() == b"two words.txt"
    kept = host.in_folder("(exit 4); code=$?; cat 'two words.txt'; exit $code")
    assert (kept.returncode, kept.stdout) == (4, b"x")


def test_a_shell_that_runs_no_script_is_refused(tmp_path: Path) -> None:
    folder = _folder()

    with pytest.raises(RuntimeError, match="LIVE_DOCKER_SHELL"):
        folder.DockerHost(_shell(tmp_path, "none"))


def test_a_path_with_backslashes_stays_whole_on_windows() -> None:
    words = _folder()._words
    program = "C:" + r"\Windows\System32\wsl.exe"
    for written in (program, f'"{program}"', f"'{program}'"):
        assert words(f"{written} -u root --", windows=True) == [
            *(program, "-u", "root", "--"),
        ]
    assert words(r"ssh my\ host '#1'", windows=False) == ["ssh", "my host", "#1"]


def test_a_program_that_is_not_there_is_named() -> None:
    with pytest.raises(RuntimeError, match="LIVE_DOCKER_SHELL.*no-such-program"):
        _folder().DockerHost("no-such-program --")


def test_a_shell_that_waits_is_given_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As ssh does for a password, with nothing on the screen."""
    folder = _folder()
    monkeypatch.setattr(folder, "PROBE_SECONDS", 0.5)
    script = tmp_path / "waits.py"
    script.write_text("import time; time.sleep(20)", encoding="utf-8")
    shell = shlex.join([Path(sys.executable).as_posix(), script.as_posix()])

    with pytest.raises(RuntimeError, match="did not answer within 0.5 seconds"):
        folder.DockerHost(shell)


class _Shell:
    """The shell of a Docker host with the project on it, whose folder
    is gone. ``down`` is what compose answers to a down."""

    def __init__(self, down: int) -> None:
        self.down, self.there, self.scripts = down, True, list[str]()

    def __call__(self, script: str, stdin: bytes | None = None) -> Any:
        self.scripts.append(script)
        code, said = 0, b""
        if script.startswith('cd "$HOME') or script.startswith("test -e"):
            code = 1
        elif " down " in script:
            code, self.there = self.down, self.down != 0
        elif "docker ps" in script and self.there:
            said = b"an-id"
        return subprocess.CompletedProcess([], code, said, b"")


def test_the_check_removes_its_own_project_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """By the project's name, also when the folder is gone."""
    folder = _folder()
    host, shell = folder.DockerHost(""), _Shell(down=0)
    monkeypatch.setattr(host, "run", shell)

    assert folder.remove(host, built=False)
    [down] = [s for s in shell.scripts if " down " in s]
    assert f"docker compose -p {folder.PROJECT} down -v" in down
    assert f"rm -rf {folder.HERE}" in shell.scripts


def test_the_folder_stays_while_the_project_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its secrets fit the volumes, and a new run would make others."""
    folder = _folder()
    host, shell = folder.DockerHost(""), _Shell(down=1)
    monkeypatch.setattr(host, "run", shell)

    assert folder.left(host)
    assert not folder.remove(host, built=False)
    assert not [s for s in shell.scripts if "rm -rf" in s]


def test_the_folders_of_a_cut_off_run_are_removed_and_no_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The ones inside first, as only a folder without one goes, and none
    that holds a mail."""
    monkeypatch.syspath_prepend(str(LIVE))
    from common.mail import remove_folders

    folders = [
        *(Folder("outer", "check 2", None, 0, 0), Folder("a", "Inbox", "inbox", 0, 0)),
        *(Folder("inner", "x", None, 0, 0, "outer"), Folder("b", "x", None, 0, 0)),
        Folder("full", "check", None, 0, 3),
    ]
    gone: list[str] = []
    mailbox: Any = SimpleNamespace(
        list_folders=lambda account_id: folders,
        delete_folder=lambda account_id, folder_id: gone.append(folder_id),
    )

    remove_folders(mailbox, "acc_1", ("check", "check 2"))

    assert gone == ["inner", "outer"]


def test_the_smtp_server_of_the_test_accounts_counts_without_an_imap_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A setting of its own in live/.env, over what discovery found."""
    monkeypatch.syspath_prepend(str(LIVE))
    from common.accounts import imap_settings

    env = {"LIVE_SMTP_HOST": "smtp.example.org", "LIVE_SMTP_PORT": "465"}
    found = {"host": "imap.example.org", "smtp_host": "x", "smtp_security": "tls"}

    assert imap_settings(env, {"username": "a"}, found) == {
        "host": "imap.example.org",
        "smtp_host": "smtp.example.org",
        "smtp_port": 465,
        "smtp_security": "tls",
        "username": "a",
    }
    named = imap_settings({"LIVE_IMAP_HOST": "own"}, {"username": "a"}, found)
    assert (named["host"], named["smtp_host"]) == ("own", "x")


def _prints_an_address(source: str) -> list[int]:
    """The lines whose ``print`` formats an address of an account. What
    ``named()`` makes of one is left out: it asks for ``--show``."""

    def shown(node: ast.AST) -> bool:
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "named":
            return False
        if isinstance(node, ast.Name) and node.id == "email":
            return True
        if isinstance(node, ast.Attribute) and node.attr == "email":
            return True
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            if node.slice.value == "email":
                return True
        return any(shown(child) for child in ast.iter_child_nodes(node))

    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "print"
        and any(shown(part) for part in node.args)
    ]


def test_no_live_check_prints_the_address_of_a_test_account() -> None:
    """The output of a run is pasted into issues, pull requests and
    chats: an account is "account 1" there, its address asks for
    ``--show``."""
    assert _prints_an_address("print(f\"== {account['email']}\")") == [1]
    assert _prints_an_address("print(f'== {email}')") == [1]
    assert _prints_an_address("print(f'== {named(1, email, show)}')") == []
    checks = [
        path
        for path in repository_files()
        if path.suffix == ".py" and path.is_relative_to(LIVE)
    ]
    assert len(checks) > 30
    printed = {
        f"{path.relative_to(ROOT).as_posix()}:{line}"
        for path in checks
        for line in _prints_an_address(path.read_text("utf-8"))
    }
    assert printed == set()


def test_an_account_is_named_with_its_address_only_on_request(processes: Any) -> None:
    from common.accounts import named

    assert named(2, "bot@example.org", show=False) == "account 2"
    assert named(2, "bot@example.org", show=True) == "account 2 (bot@example.org)"


@pytest.fixture
def service_checks(monkeypatch: pytest.MonkeyPatch) -> Any:
    """``live/mailbox-service/microsoft.py``, with what it imports from
    beside it."""
    monkeypatch.syspath_prepend(str(LIVE))
    monkeypatch.syspath_prepend(str(LIVE / "mailbox-service"))
    for name in [n for n in sys.modules if n.split(".")[0] == "service_common"]:
        monkeypatch.delitem(sys.modules, name)
    spec = importlib.util.spec_from_file_location(
        "live_microsoft", LIVE / "mailbox-service" / "microsoft.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _accounts(*held: tuple[str, str]) -> tuple[httpx.Client, list[Any]]:
    """A service with these accounts of one address, each its id and its
    status, and what it was asked to sign in."""
    items = [
        {"id": i, "status": s, "provider": "microsoft", "email": "bot@example.org"}
        for i, s in held
    ]
    signed: list[Any] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/accounts":
            return httpx.Response(200, json={"items": items})
        signed.append(json.loads(request.content))
        return httpx.Response(409, json={"error": {"message": "enough"}})

    client = httpx.Client(
        base_url="http://127.0.0.1:1", transport=httpx.MockTransport(answer)
    )
    return client, signed


def test_a_run_takes_a_connected_account_of_the_address(service_checks: Any) -> None:
    """The database of these checks is kept, and held five of one."""
    client, _ = _accounts(("old", "needs_reauth"), ("new", "connected"))
    found = service_checks.account_of(client, "microsoft", "bot@example.org")
    assert found["id"] == "new"
    client, _ = _accounts(("old", "needs_reauth"))
    found = service_checks.account_of(client, "microsoft", "bot@example.org")
    assert found["id"] == "old"
    client, _ = _accounts()
    assert service_checks.account_of(client, "microsoft", "bot@example.org") is None


def test_connect_signs_the_account_in_again_that_is_there(service_checks: Any) -> None:
    client, signed = _accounts(("old", "needs_reauth"))
    service_checks.connect_with_code(client, "bot@example.org", show=False)
    assert signed == [{"account_id": "old"}]
    client, signed = _accounts()
    service_checks.connect_with_code(client, "bot@example.org", show=False)
    assert signed == [{}]
