"""The production folder with connected apps
(containers/production/mailbox-service-with-mcp-connector/) set up once
as a project of its own on the Docker host, for ``mcp_production.py``.

The Docker host is reached by the shell ``LIVE_DOCKER_SHELL`` names, such
as ``wsl -u root --``, or this machine when it is empty.
The folder's files go there as a tar on stdin, into a folder of its own
in the home of that shell, and so do the build contexts of the images:
no path of this machine stands in a file. The project publishes its
ports on 127.0.0.1 alone, and everything the check does touches this
project alone. Nothing setup.sh prints is shown: a one-time password
stands in it.
"""

from __future__ import annotations

import io
import os
import re
import shlex
import subprocess
import tarfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).parents[3]
FOLDER = "containers/production/mailbox-service-with-mcp-connector"
# The project, its folder in the home of the Docker host's shell, and
# the tag of the images built from the checkout.
PROJECT = "mailbox-production-check"
HOME_FOLDER = "mailbox-production-check"
TAG = "live-check"
IMAGES = {
    "mailbox-service": "ghcr.io/benethos-hub/benethos-mailbox-service",
    "mailbox-mcp": "ghcr.io/benethos-hub/benethos-mailbox-mcp",
}
# The two host ports of the project, on 127.0.0.1 alone, whatever
# address the folder is set up for. A proxy in front of Caddy's port
# makes a public address, never the check.
CADDY_PORT = 36443
SERVICE_PORT = 36080
OVERRIDE = f"""services:
  mailbox-service:
    ports: !override
      - "127.0.0.1:{SERVICE_PORT}:8080"
  caddy:
    ports: !override
      - "127.0.0.1:{CADDY_PORT}:443"
  mcp-connector:
    environment:
      MAILBOX_MCP_RIGHTS_SECONDS: "2"
"""
# The check's app goes back to this computer, as the MCP SDK's client
# does in mcp_oauth.py.
SERVICE_ENV = "MAILBOX_SERVICE_CONNECT_LOOPBACK=true\n"
HERE = f'"$HOME/{HOME_FOLDER}"'
# What setup.sh prints just before the one-time password of admin.
FIRST_ADMIN = "The first administrator, with a one-time password:"


# The ways a shell hands a command on. One hands on each word as it is.
# Another reads the script once more before sh does and puts its own
# variables into it. Another, such as ssh, joins the words first, so a
# script of several words reaches sh as its first word alone.
FORMS: tuple[Callable[[str], list[str]], ...] = (
    lambda script: ["sh", "-c", script],
    lambda script: ["sh", "-c", re.sub(r"[$`]", r"\\\g<0>", script)],
    lambda script: [shlex.join(["sh", "-c", script])],
)
# What tells them apart, harmless on any machine: an exit code kept in a
# variable, a command in the script, and two blanks between words.
PROBE = '(exit 3); code=$?; echo "$code  `echo read`"; exit $code'
PROBED = (3, b"3  read")


# How long the shell may take for it, in seconds. One that waits, such as
# ssh for a password, would hold the check up without a word.
PROBE_SECONDS = 30.0


def _words(shell: str, windows: bool = os.name == "nt") -> list[str]:
    """``shell`` as the words of a command. On Windows a backslash is part
    of a path, not of the quoting."""
    words = shlex.shlex(shell, posix=True)
    words.whitespace_split = True
    words.commenters = ""
    if windows:
        words.escape = ""
    return list(words)


class DockerHost:
    """The shell of the Docker host, each command a script of ``sh -c``,
    its output kept and never printed."""

    def __init__(self, shell: str) -> None:
        self._prefix = _words(shell)
        self._form = self._found_form() if self._prefix else FORMS[0]

    def _found_form(self) -> Callable[[str], list[str]]:
        """The way a script reaches the shell whole. Without one nothing is
        run: half of a script would act in the wrong folder."""
        for form in FORMS:
            try:
                done = self._called(form(PROBE), timeout=PROBE_SECONDS)
            except OSError:
                raise RuntimeError(
                    f"LIVE_DOCKER_SHELL names a program that is not found: "
                    f"{self._prefix[0]}"
                ) from None
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    f"LIVE_DOCKER_SHELL names a shell that did not answer within "
                    f"{PROBE_SECONDS:g} seconds: does it wait for a password?"
                ) from None
            if (done.returncode, done.stdout.strip()) == PROBED:
                return form
        raise RuntimeError("LIVE_DOCKER_SHELL names a shell that runs no script whole")

    def _called(
        self,
        command: list[str],
        stdin: bytes | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [*self._prefix, *command],
            input=stdin,
            capture_output=True,
            check=False,
            timeout=timeout,
        )

    def run(
        self, script: str, stdin: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return self._called(self._form(script), stdin)

    def in_folder(self, script: str) -> subprocess.CompletedProcess[bytes]:
        return self.run(f"cd {HERE} && {script}")

    def compose(self, arguments: str) -> subprocess.CompletedProcess[bytes]:
        """A command of compose on the project of this check, in its
        folder, whose files compose reads."""
        return self.in_folder(f"docker compose -p {PROJECT} {arguments}")


def _tar(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _versioned(folder: str) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", folder],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return listed.stdout.split()


def context() -> bytes:
    """The build context of the two images, as .dockerignore lets it
    through: pyproject.toml, uv.lock and packages/ without their tests,
    and the two Dockerfiles."""
    files: dict[str, bytes] = {}
    for path in _versioned("pyproject.toml") + _versioned("uv.lock"):
        files[path] = (ROOT / path).read_bytes()
    for path in _versioned("packages"):
        parts = Path(path).parts
        if "tests" in parts or "__pycache__" in parts:
            continue
        files[path] = (ROOT / path).read_bytes()
    for image in IMAGES:
        path = f"containers/images/{image}/Dockerfile"
        files[path] = (ROOT / path).read_bytes()
    return _tar(files)


def build(host: DockerHost) -> list[str]:
    """The two images built from the checkout, tagged as the folder names
    them. The images that failed, by name."""
    tar = context()
    failed = []
    for image, name in IMAGES.items():
        made = host.run(
            f"docker build -q -f containers/images/{image}/Dockerfile "
            f"-t {name}:{TAG} -",
            stdin=tar,
        )
        if made.returncode != 0:
            failed.append(image)
    return failed


def settings(domain: str, version: str) -> str:
    """``.env`` from the folder's template: the version, the address,
    Caddy's own certificate authority, and the project's name."""
    text = (ROOT / FOLDER / ".env.example").read_text("utf-8")
    values = {"MAILBOX_VERSION": version, "MAILBOX_DOMAIN": domain}
    values["MAILBOX_TLS"] = "internal"
    for name, value in values.items():
        text, count = re.subn(rf"^{name}=.*$", f"{name}={value}", text, flags=re.M)
        if count != 1:
            raise RuntimeError(f"the template names {name} {count} times")
    return text + f"COMPOSE_PROJECT_NAME={PROJECT}\n"


def exists(host: DockerHost) -> bool:
    return host.run(f"test -e {HERE}").returncode == 0


def send(host: DockerHost, domain: str, version: str, loopback: bool) -> bool:
    """The folder's versioned files into its own folder on the Docker
    host, with ``.env``, ``service.env`` and the override of the ports.
    ``loopback`` lets an app go back to this computer, as the check's
    does."""
    files = {
        path.removeprefix(f"{FOLDER}/"): (ROOT / path).read_bytes()
        for path in _versioned(FOLDER)
    }
    files[".env"] = settings(domain, version).encode()
    files["service.env"] = (SERVICE_ENV if loopback else "").encode()
    files["compose.override.yaml"] = OVERRIDE.encode()
    sent = host.run(f"mkdir -p {HERE} && tar -xf - -C {HERE}", stdin=_tar(files))
    return sent.returncode == 0


def setup(host: DockerHost, keep_log: bool) -> tuple[bool, str]:
    """``sh setup.sh``, and the one-time password of admin it printed.
    With ``keep_log`` its output stays in ``setup.log`` beside it, readable
    by the shell's user alone, for a person who signs in later."""
    if keep_log:
        done = host.in_folder(
            "umask 077 && sh setup.sh > setup.log 2>&1; code=$?; cat setup.log; "
            "exit $code"
        )
    else:
        done = host.in_folder("sh setup.sh")
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    password = ""
    if FIRST_ADMIN in lines:
        after = [ln.strip() for ln in lines[lines.index(FIRST_ADMIN) + 1 :]]
        password = next((ln for ln in after if ln), "")
    return done.returncode == 0, password


def said(done: subprocess.CompletedProcess[bytes]) -> str:
    """The last line of a command that failed, for a check's detail.
    Only for commands that print no secret."""
    text = (done.stderr or done.stdout).decode("utf-8", "replace").strip()
    return text.splitlines()[-1][:200] if text else f"exit {done.returncode}"


def published(host: DockerHost) -> list[tuple[str, str]]:
    """The host addresses the project's containers publish, each as its
    address and port."""
    listed = host.run(
        f"docker ps --filter label=com.docker.compose.project={PROJECT} "
        "--format '{{.Ports}}'"
    )
    text = listed.stdout.decode("utf-8", "replace")
    return re.findall(r"([0-9.]+|\[?[0-9a-f:]*\]?):(\d+)->", text)


# What setup.sh leaves open to the group or others on purpose: the
# folder Caddy reads its certificate through, and a certificate
# authority, which is no secret.
OPEN_FOLDER = "secrets/tls"
OPEN_ENDING = "ca.pem"
# Every file and folder of secrets/ and setup.log, where there, that
# gives the group or others any right, with its mode. Not .env: the
# check writes it itself, and it holds no secret. POSIX find: -perm /077
# is GNU's alone.
OPEN_TO_OTHERS = (
    "test -d secrets && find . \\( -path ./setup.log "
    "-o -path ./secrets -o -path './secrets/*' \\) "
    "\\( -perm -040 -o -perm -020 -o -perm -010 "
    "-o -perm -004 -o -perm -002 -o -perm -001 \\) -exec ls -ld {} +"
)


def open_to_others(host: DockerHost) -> list[tuple[str, str]] | None:
    """The mode and path of every file and folder of the setup's secrets
    that gives the group or others a right, but those open on purpose.
    None when the host could not tell. Names alone, no content."""
    done = host.in_folder(OPEN_TO_OTHERS)
    if done.returncode != 0:
        return None
    found = []
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        mode, path = fields[0], fields[-1].removeprefix("./")
        if path != OPEN_FOLDER and not path.endswith(OPEN_ENDING):
            found.append((mode, path))
    return found


def root_certificate(host: DockerHost) -> str:
    """The certificate of Caddy's own authority, which signed the
    project's certificate."""
    done = host.compose("exec -T caddy cat /data/caddy/pki/authorities/local/root.crt")
    return done.stdout.decode("ascii", "replace") if done.returncode == 0 else ""


def restart(host: DockerHost, services: str) -> bool:
    done = host.compose(f"restart {services}")
    if done.returncode != 0:
        return False
    return host.compose("up -d --wait").returncode == 0


def janitor(host: DockerHost) -> bool:
    return host.compose("run --rm hydra-janitor").returncode == 0


# Hydra's dump, its stop and its restore, as the folder's README writes
# them.
HYDRA_STOP = "stop hydra-public hydra-admin"
HYDRA_DUMP = "exec -T hydra-postgres pg_dump -U postgres -d hydra -Fc > hydra.dump"
HYDRA_RESTORE = (
    "exec -T hydra-postgres pg_restore -U postgres -d hydra --clean --if-exists"
    " < hydra.dump"
)


def hydra_restored(host: DockerHost) -> tuple[bool, str]:
    """Hydra's database dumped, Hydra stopped, the dump restored over its
    tables, Hydra started. Whether all of it went, else the step that
    failed."""
    for step, arguments in (
        ("the dump", HYDRA_DUMP),
        ("the stop", HYDRA_STOP),
        ("the restore", HYDRA_RESTORE),
        ("the start", "up -d --wait"),
    ):
        done = host.compose(arguments)
        if done.returncode != 0:
            return False, f"{step}: {said(done)}"
    return True, ""


def left(host: DockerHost) -> bool:
    """Whether a container or a volume of the project is there, by its
    label. Without an answer of Docker it counts as there."""
    label = f"label=com.docker.compose.project={PROJECT}"
    listed = host.run(
        f"docker ps -aq --filter {label} && docker volume ls -q --filter {label}"
    )
    return listed.returncode != 0 or bool(listed.stdout.strip())


def remove(host: DockerHost, built: bool) -> bool:
    """The project with its volumes and networks, its folder with the
    secrets, and the images built from the checkout. Nothing else.
    Compose finds the project by its name, from a folder without a
    compose file, so it needs no folder of this check. That folder stays
    while anything of the project does: its secrets fit its volumes."""
    host.run(f"cd / && docker compose -p {PROJECT} down -v --remove-orphans")
    if not left(host):
        host.run(f"rm -rf {HERE}")
    if built:
        names = " ".join(f"{name}:{TAG}" for name in IMAGES.values())
        host.run(f"docker rmi {names}")
    return not left(host) and not exists(host)
