"""The three test folders of containers/: each removes its compose
project with a down.sh of its own and keeps its secrets/, so the next
setup.sh gives the same passwords and certificates. And what every
setup.sh of containers/ writes into a certificate it makes."""

from __future__ import annotations

import re

import pytest

from .compose_helpers import CONTAINERS

FOLDERS = ("test-mail-server", "test-database", "test-authorization-server")
PROJECT = re.compile(r"^name: (\S+)$", re.M)


@pytest.mark.parametrize("folder", FOLDERS)
def test_down_removes_the_project_of_its_compose_file(folder: str) -> None:
    place = CONTAINERS / folder
    (project,) = PROJECT.findall((place / "compose.yaml").read_text("utf-8"))
    down = (place / "down.sh").read_text("utf-8")
    assert f"label=com.docker.compose.project={project}" in down


@pytest.mark.parametrize("folder", FOLDERS)
def test_down_removes_no_file(folder: str) -> None:
    down = (CONTAINERS / folder / "down.sh").read_text("utf-8")
    assert not re.search(r"^\s*rm\b", down, re.M)


def test_the_cli_of_the_mail_server_gets_no_folder_of_the_host() -> None:
    """The certificate goes to it as text. The folder it lies in holds the
    key of the test CA, which a person may have told a client to trust."""
    setup = (CONTAINERS / "test-mail-server" / "setup.sh").read_text("utf-8")
    runs = re.findall(r"docker run (?:.*\\\n)*.*", setup)
    assert runs
    for run in runs:
        assert not re.search(r"\s(-v|--volume|--mount)\b", run), run


def test_the_mail_server_stops_at_an_object_that_was_not_made() -> None:
    """The id is the last step of a pipeline, whose status hides that of
    the CLI: left empty, the setup went on and ended elsewhere."""
    setup = (CONTAINERS / "test-mail-server" / "setup.sh").read_text("utf-8")
    ids = re.findall(r"^(\w+_id)=\$\(cli ", setup, re.M)
    assert ids
    for name in ids:
        assert f'[ -n "${name}" ] || {{ say "' in setup, name


@pytest.mark.parametrize("folder", FOLDERS)
def test_the_readme_runs_down_in_run_it(folder: str) -> None:
    readme = (CONTAINERS / folder / "README.md").read_text("utf-8")
    run_it = readme.split("## Run it", 1)[1].split("\n## ", 1)[0]
    assert f"sh containers/{folder}/down.sh" in run_it


def _of_openssl(call: str) -> dict[str, list[str]]:
    """Each call of openssl that starts with ``call``, whole, by its
    script under containers/."""
    found = {
        path.relative_to(CONTAINERS).as_posix(): re.findall(
            rf"openssl {re.escape(call)} (?:.*\\\n)*.*", path.read_text("utf-8")
        )
        for path in CONTAINERS.rglob("*.sh")
    }
    return {name: calls for name, calls in found.items() if calls}


def test_every_ca_says_that_it_is_one() -> None:
    """Since Python 3.13 a client refuses a CA without the two extensions:
    the setup then ends where it first asks the server."""
    made = _of_openssl("req -x509")
    assert len(made) >= 4
    for name, calls in made.items():
        for call in calls:
            assert '-addext "basicConstraints=critical,CA:TRUE"' in call, name
            assert '-addext "keyUsage=critical,keyCertSign,cRLSign"' in call, name


def test_every_certificate_is_one_of_a_server() -> None:
    signed = _of_openssl("x509 -req")
    assert signed.keys() == _of_openssl("req -x509").keys()
    for name, calls in signed.items():
        script = (CONTAINERS / name).read_text("utf-8")
        written = re.findall(r"^\s*printf 'subjectAltName=.*", script, re.M)
        assert len(written) == len(calls), name
        assert all("\\nextendedKeyUsage=serverAuth\\n'" in w for w in written), name
