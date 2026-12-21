"""The MCP server's entry in the MCP Registry.

An entry cannot be changed once the registry took it, so what it repeats
from the package is held to the package here: the version, the name in
all places that name it, the description, the settings and the icons. The
job mcp-registry of publish.yml sends it.
"""

from __future__ import annotations

import json
import re
from typing import Any

from benethos_mailbox_client import environment
from benethos_mailbox_mcp.settings import config

from .publish_helpers import MCP, ROOT, project_of, workflow_job
from .repository_helpers import RAW, REPOSITORY

ENTRY = ROOT / ".github" / "publish" / "mcp-registry" / "server.json"
OWNER = "benethos-hub"


def _entry() -> dict[str, Any]:
    return dict(json.loads(ENTRY.read_text("utf-8")))


def _packages(kind: str) -> list[dict[str, Any]]:
    return [p for p in _entry()["packages"] if p["registryType"] == kind]


def test_the_entry_names_the_packages_version() -> None:
    version = project_of(MCP)["version"]
    assert _entry()["version"] == version
    assert [p["version"] for p in _packages("pypi")] == [version]


def test_the_entry_lists_pypi_the_image_and_the_bundle() -> None:
    assert [p["registryType"] for p in _entry()["packages"]] == [
        "pypi",
        "oci",
        "mcpb",
    ]
    (package,) = _packages("pypi")
    assert package["identifier"] == project_of(MCP)["name"]
    assert package["registryBaseUrl"] == "https://pypi.org"
    assert package["transport"] == {"type": "stdio"}


def _named(arguments: list[dict[str, str]]) -> list[tuple[str, str | None]]:
    return [(a["name"], a.get("value")) for a in arguments if a["type"] == "named"]


def test_the_image_is_the_one_the_release_pushes() -> None:
    """Its tag is the version, and it runs over stdio, locked down as
    the other images run: read-only, no capabilities, no new
    privileges, no health check of the port it does not open."""
    (image,) = _packages("oci")
    assert image["identifier"] == (
        f"ghcr.io/{OWNER}/{project_of(MCP)['name']}:{project_of(MCP)['version']}"
    )
    assert (image["runtimeHint"], image["transport"]) == ("docker", {"type": "stdio"})
    assert _named(image["packageArguments"]) == [("--transport", "stdio")]
    assert _named(image["runtimeArguments"]) == [
        ("-i", None),
        ("--rm", None),
        ("--no-healthcheck", None),
        ("--read-only", None),
        ("--tmpfs", "/tmp"),
        ("--cap-drop", "ALL"),
        ("--security-opt", "no-new-privileges:true"),
        ("--add-host", "host.docker.internal:host-gateway"),
    ]


def test_the_image_asks_for_the_address_of_the_service() -> None:
    """In the container 127.0.0.1 is the container, so the address has no
    default there and is required. http stays off unless set."""
    (image,) = _packages("oci")
    settings = {v["name"]: v for v in image["environmentVariables"]}
    assert list(settings) == [
        environment.TOKEN_ENV,
        environment.URL_ENV,
        environment.ALLOW_HTTP_ENV,
        config.variable("attach_urls"),
    ]
    token = settings[environment.TOKEN_ENV]
    assert (token["isRequired"], token["isSecret"]) == (True, True)
    address = settings[environment.URL_ENV]
    assert address["isRequired"] is True
    assert "default" not in address
    assert "host.docker.internal" in address["description"]
    allow = settings[environment.ALLOW_HTTP_ENV]
    assert (allow["isRequired"], allow["default"]) == (False, "false")


def test_the_image_names_the_entry_it_belongs_to() -> None:
    """The registry takes an image only with this label, read from the
    image configuration."""
    dockerfile = (ROOT / "containers/images/mailbox-mcp/Dockerfile").read_text("utf-8")
    assert (
        f'LABEL io.modelcontextprotocol.server.name="{_entry()["name"]}"' in dockerfile
    )


def test_the_bundle_is_the_one_the_release_carries() -> None:
    """The action publish/mcp-registry fills in the checksum of the very
    file the release carries. Until then the entry holds its placeholder
    of zeros."""
    version = project_of(MCP)["version"]
    (bundle,) = _packages("mcpb")
    assert bundle["identifier"] == (
        f"{REPOSITORY}/releases/download/v{version}/"
        f"{project_of(MCP)['name']}-{version}.mcpb"
    )
    assert bundle["fileSha256"] == "0" * 64
    assert bundle["transport"] == {"type": "stdio"}


def test_the_description_is_the_packages() -> None:
    description = _entry()["description"]
    assert description == project_of(MCP)["description"]
    assert len(description) <= 100


def test_the_name_lies_in_the_owners_namespace() -> None:
    entry = _entry()
    assert entry["name"] == f"io.github.{OWNER}/{project_of(MCP)['name']}"
    assert entry["repository"] == {
        "url": REPOSITORY,
        "source": "github",
    }


def test_the_readme_on_pypi_proves_the_name_once() -> None:
    """The registry reads the README of the version on PyPI. The name
    ends at a space, a line end or the end of the comment."""
    readme = (MCP / project_of(MCP)["readme"]).read_text("utf-8")
    found = re.findall(r"mcp-name: (\S+?)(?=\s|-->|$)", readme, re.M)
    assert found == [_entry()["name"]]
    assert f"<!-- mcp-name: {_entry()['name']} -->" in readme


def test_the_settings_are_the_clients() -> None:
    """Over stdio the server needs a token. The address has the
    client's default, and http to another machine stays off unless
    set."""
    (package,) = _packages("pypi")
    settings = {v["name"]: v for v in package["environmentVariables"]}
    assert list(settings) == [
        environment.TOKEN_ENV,
        environment.URL_ENV,
        environment.ALLOW_HTTP_ENV,
        config.variable("attach_dirs"),
        config.variable("attach_urls"),
    ]
    token = settings[environment.TOKEN_ENV]
    assert (token["isRequired"], token["isSecret"]) == (True, True)
    address = settings[environment.URL_ENV]
    assert address["isRequired"] is False
    assert address["default"] == environment.DEFAULT_URL
    allow = settings[environment.ALLOW_HTTP_ENV]
    assert (allow["isRequired"], allow["format"], allow["default"]) == (
        False,
        "boolean",
        "false",
    )
    assert not any(v.get("isSecret") for v in settings.values() if v is not token)


def test_the_files_to_attach_are_optional() -> None:
    """Both settings on PyPI, without a default, the folders as a list. The
    image runs read-only without a mount, so it names the addresses alone
    and says what a folder needs."""
    (package,) = _packages("pypi")
    (image,) = _packages("oci")
    folder, addresses = (config.variable(n) for n in ("attach_dirs", "attach_urls"))
    on_pypi = {v["name"]: v for v in package["environmentVariables"]}
    in_image = {v["name"]: v for v in image["environmentVariables"]}
    # A list of folders between commas: no single path.
    assert on_pypi[folder]["format"] == "string"
    assert "Comma-separated folders" in on_pypi[folder]["description"]
    assert folder not in in_image
    assert folder in in_image[addresses]["description"]
    for setting in (on_pypi[folder], on_pypi[addresses], in_image[addresses]):
        assert setting["isRequired"] is False
        assert "default" not in setting and not setting.get("isSecret")
    assert not any(
        "--volume" in a["name"] or a["name"] == "-v" for a in image["runtimeArguments"]
    )


def test_each_icon_is_a_file_of_the_repository() -> None:
    for icon in _entry()["icons"]:
        assert icon["src"].startswith(RAW), icon["src"]
        assert len(icon["src"]) <= 255
        path = ROOT / icon["src"].removeprefix(RAW)
        assert path.is_file(), path
        if icon["mimeType"] == "image/png":
            png = path.read_bytes()
            size = [int.from_bytes(png[at : at + 4], "big") for at in (16, 20)]
            assert icon["sizes"] == ["{}x{}".format(*size)]


def test_the_job_waits_for_the_packages() -> None:
    """The registry checks the package on PyPI, the image and the bundle
    on the release when it takes the entry, and a pre-release is never
    listed.
    The action publish/mcp-registry checks the tag, fills in the checksum
    and publishes the entry at its default path, this one."""
    job = workflow_job("mcp-registry")
    assert re.search(r"^    needs: \[pypi-mcp, ghcr-publish, mcpb-bundle\]$", job, re.M)
    assert "!github.event.release.prerelease" in job
    assert "contents: read" in job and "id-token: write" in job
    assert job.rstrip().endswith(
        "- uses: benethos-hub/.github/actions/publish/mcp-registry@main"
    )
    assert ENTRY.relative_to(ROOT).as_posix() == (
        ".github/publish/mcp-registry/server.json"
    )
