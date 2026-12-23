"""The three test folders of containers/: each removes its compose
project with a down.sh of its own and keeps its secrets/, so the next
setup.sh gives the same passwords and certificates."""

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
