"""setup.sh of the two production folders, run with a stand-in for
docker: a first run cut off half way and the run after it, and a second
run with a certificate of one's own."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from .compose_helpers import CONTAINERS
from .docker_helpers import NEEDS_SH, run_script, stand_in, takes_the_stand_in

pytestmark = NEEDS_SH


@pytest.fixture(
    params=["mailbox-service", "mailbox-service-with-mcp-connector"],
)
def folder(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """A copy of the folder, with the stand-in beside it."""
    copy = tmp_path / "folder"
    shutil.copytree(
        CONTAINERS / "production" / request.param,
        copy,
        ignore=shutil.ignore_patterns("secrets", ".env", "service.env"),
    )
    stand_in(folder=copy)
    template = (copy / ".env.example").read_text(encoding="utf-8")
    settings = template.replace("MAILBOX_DOMAIN=\n", "MAILBOX_DOMAIN=mail.example\n")
    (copy / ".env").write_text(settings, encoding="utf-8", newline="\n")
    return copy


def _setup(folder: Path, fails: str = "") -> tuple[int, str, str]:
    return run_script(folder, "setup.sh", fails=fails)


def test_a_run_cut_off_before_the_administrator_is_told_by_the_next(
    folder: Path,
) -> None:
    code, said, _ = _setup(folder, fails="create-admin")
    assert code != 0 and "the-recovery-key" in said

    code, said, calls = _setup(folder)
    assert code == 0
    # None is made by itself: one renamed or deleted on purpose stays away.
    assert "create-admin" not in calls
    command = "docker compose run --rm mailbox-service users create-admin"
    assert command in said


def test_a_key_the_service_could_not_read_is_made_anew(folder: Path) -> None:
    """Cut off between the key and its owner, no key is kept."""
    code, _, _ = _setup(folder, fails="--entrypoint chown")
    assert code != 0
    assert (folder / "secrets/master_key").read_bytes() == b""

    code, _, calls = _setup(folder)
    assert code == 0
    assert "keys generate" in calls
    key = folder / "secrets/master_key"
    assert key.read_text(encoding="utf-8") == "an-invented-key\n"
    assert not [p.name for p in (folder / "secrets").iterdir() if ".new" in p.name]


def test_no_key_is_kept_when_none_was_made(folder: Path) -> None:
    code, said, _ = _setup(folder, fails="keys generate")

    assert code != 0
    assert "nothing to keep as secrets/master_key" in said
    assert (folder / "secrets/master_key").read_bytes() == b""


def test_a_certificate_of_ones_own_is_closed_in_the_container(folder: Path) -> None:
    """From the second run on its key belongs to root, and only root may
    change its mode."""
    (folder / "secrets/tls").mkdir(parents=True)
    (folder / "secrets/tls/server.key").write_text("x", encoding="utf-8")

    code, _, calls = _setup(folder)

    assert code == 0
    [closing] = [c for c in calls.splitlines() if "server.key" in c]
    assert closing.startswith("run --rm") and "chmod 600 /certs/server.key" in closing
    script = (folder / "setup.sh").read_text(encoding="utf-8")
    assert "chmod 600 secrets/tls" not in script


def test_another_docker_is_never_run(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="finds another docker"):
        takes_the_stand_in({**os.environ, "PATH": str(tmp_path)})
