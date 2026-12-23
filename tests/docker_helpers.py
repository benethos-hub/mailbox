"""A script of a folder of containers/, run with a stand-in for docker:
it acts on no container of this machine."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from .scripts_helpers import posix_shell

SH = posix_shell()
NEEDS_SH = pytest.mark.skipif(SH is None, reason="the scripts need sh")

# In place of docker: it writes down each call, answers as the images do,
# and fails at the call that holds the text of the file "fails".
DOCKER = r"""#!/bin/sh
here=$(dirname "$0")
printf '%s\n' "$*" >>"$here/calls"
[ ! -s "$here/fails" ] || case "$*" in *"$(cat "$here/fails")"*) exit 1 ;; esac
case "$*" in
    *"config --images"*) echo ghcr.io/example/benethos-mailbox-service:1 ;;
    *"keys generate"*) echo an-invented-key ;;
    *"keys init"*)
        [ ! -e "$here/keys" ] || { echo "already initialized" >&2; exit 1; }
        : >"$here/keys"
        echo the-recovery-key ;;
    *"users create-admin"*) echo the-one-time-word ;;
    "ps -aq"*) echo an-id ;;
    *psql*) cat >/dev/null ;;
esac
"""


def stand_in(folder: Path) -> None:
    """The stand-in, beside a copy of a folder."""
    programs = folder.parent / "programs"
    programs.mkdir()
    docker = programs / "docker"
    docker.write_text(DOCKER, encoding="utf-8", newline="\n")
    docker.chmod(0o755)


def takes_the_stand_in(env: dict[str, str]) -> None:
    """The shell of the script finds the stand-in for docker and nothing
    else: the script would act on the containers of this machine."""
    assert SH is not None
    found = subprocess.run(
        [SH, "-c", 'test -x "$(command -v docker)" && cat "$(command -v docker)"'],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert found.stdout == DOCKER, "the shell finds another docker"


def run_script(
    folder: Path, *command: str, fails: str = "", settings: dict[str, str] | None = None
) -> tuple[int, str, str]:
    """The exit code of a script of ``folder``, what it said, and the
    calls of docker. The call that holds ``fails`` fails."""
    assert SH is not None
    programs = folder.parent / "programs"
    (programs / "fails").write_text(fails, encoding="utf-8")
    (programs / "calls").write_text("", encoding="utf-8")
    # The real docker stays behind the stand-in on the path. Were it ever
    # taken, on a disk that runs no file for example, it would reach no
    # daemon, and the check below comes before the script.
    env = {
        **os.environ,
        **(settings or {}),
        "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}",
        "DOCKER_HOST": "tcp://127.0.0.1:9",
        "DOCKER_CONTEXT": "default",
    }
    takes_the_stand_in(env)
    done = subprocess.run(
        [SH, *command],
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    calls = (programs / "calls").read_text(encoding="utf-8")
    return done.returncode, done.stdout + done.stderr, calls
