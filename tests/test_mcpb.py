"""The Claude Desktop bundle of the MCP server.

The manifest is committed as it ships, so nothing makes it anew on a
release. What it repeats from the package is held to the package here:
the version, the metadata, the tools and the settings. The bundle itself
is staged by .github/publish/mcpb/build.py, which runs into a temporary
folder below.
"""

from __future__ import annotations

import inspect
import json
import re
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from packaging.requirements import Requirement

from benethos_mailbox_client import environment
from benethos_mailbox_mcp import cli
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.settings import config as mcp_config
from benethos_mailbox_mcp.tools import TOOLS

from .publish_helpers import MCP, ROOT, project_of, workflow_job
from .scripts_helpers import script_module

BUNDLE = ROOT / ".github" / "publish" / "mcpb"


def _manifest() -> dict[str, Any]:
    return dict(json.loads((BUNDLE / "manifest.json").read_text("utf-8")))


def _build() -> ModuleType:
    return script_module("mcpb_build", BUNDLE / "build.py")


def _first_sentence(text: str) -> str:
    """A tool's description cut to its first sentence, as Claude Desktop
    shows it before the install. "e.g." ends no sentence."""
    line = " ".join(text.split()).replace("`", "")
    head = re.split(r"(?<!e\.g)(?<!i\.e)\. ", line)[0]
    return head.rstrip(".") + "."


def test_the_bundle_has_the_packages_version_and_metadata() -> None:
    manifest, project = _manifest(), project_of(MCP)
    assert manifest["name"] == project["name"]
    assert manifest["version"] == project["version"]
    assert manifest["description"] == project["description"]
    assert manifest["keywords"] == project["keywords"]
    assert manifest["author"] == {"name": project["authors"][0]["name"]}
    assert manifest["license"] == project["license"]
    assert manifest["compatibility"]["runtimes"] == {
        "python": project["requires-python"]
    }


def test_the_bundle_lists_every_tool_in_order() -> None:
    """Which of them a token sees depends on its rights. Claude Desktop
    shows all of them before the install."""
    wanted = [
        {
            "name": tool.fn.__name__,
            "description": _first_sentence(tool.fn.__doc__ or ""),
        }
        for tool in TOOLS
    ]
    listed = _manifest()["tools"]
    assert listed == wanted, "expected:\n" + json.dumps(wanted, indent=2)
    assert all(inspect.getdoc(tool.fn) for tool in TOOLS)


def test_the_files_to_attach_are_optional_and_off_when_left_empty() -> None:
    """Folders to pick and a field for the addresses, both optional. Each
    has an empty default: Claude Desktop leaves a variable without a value
    or a default as it is written, which the server would take for a
    folder. An empty setting counts as not set."""
    config = _manifest()["user_config"]
    assert list(config)[3:] == ["attach_dirs", "attach_urls"]
    folders, addresses = config["attach_dirs"], config["attach_urls"]
    assert (folders["type"], addresses["type"]) == ("directory", "string")
    assert (folders["required"], folders["default"]) == (False, [])
    assert (addresses["required"], addresses["default"]) == (False, "")
    assert folders["multiple"] is True and not addresses.get("multiple")
    assert not folders.get("sensitive") and not addresses.get("sensitive")
    assert TokenSettings.model_config["env_ignore_empty"] is True


def test_the_folders_reach_the_server_as_arguments() -> None:
    """mcpb fills a field of several values into ``args`` alone, one
    argument each, and nothing at all when none is picked. The option
    takes them so, and none counts as not given."""
    args = _manifest()["server"]["mcp_config"]["args"]
    assert args[-2:] == ["--attach-dir", "${user_config.attach_dirs}"]
    option = next(
        a
        for a in cli.options.parser("token")._actions
        if "--attach-dir" in a.option_strings
    )
    assert (option.nargs, type(option).__name__) == ("*", "_ExtendAction")


def test_uv_starts_the_locked_server() -> None:
    server = _manifest()["server"]
    assert server["type"] == "uv"
    assert server["entry_point"] == "server.py"
    args = server["mcp_config"]["args"]
    assert server["mcp_config"]["command"] == "uv"
    assert args[:1] == ["run"] and args[-3] == server["entry_point"]
    assert "--frozen" in args
    assert (BUNDLE / server["entry_point"]).is_file()


def test_the_readme_counts_the_extension_among_the_locked_installs() -> None:
    """While the extension runs with ``--frozen``, the MCP server's
    README names it among the installs that run the versions locked at
    the release, not among those that take a patch by themselves."""
    assert "--frozen" in _manifest()["server"]["mcp_config"]["args"]
    text = " ".join((MCP / "README.md").read_text(encoding="utf-8").split())
    assert (
        "The Claude Desktop extension and the container image run the versions locked"
        in text
    )
    assert "`pip` or the Claude Desktop extension, takes a patch" not in text


def test_the_settings_are_the_clients() -> None:
    """A token, required and kept secret. The address with the client's
    default, and http to another machine off unless switched on. The
    server sends nothing to a service of anyone else, so the manifest
    names no privacy policy."""
    manifest = _manifest()
    config = manifest["user_config"]
    assert list(config)[:3] == ["service_token", "service_url", "allow_http"]
    token, address, allow = list(config.values())[:3]
    assert (token["type"], token["sensitive"], token["required"]) == (
        "string",
        True,
        True,
    )
    assert (address["required"], address["default"]) == (False, environment.DEFAULT_URL)
    assert (allow["type"], allow["required"], allow["default"]) == (
        "boolean",
        False,
        False,
    )
    assert not address.get("sensitive") and not allow.get("sensitive")
    assert manifest["server"]["mcp_config"]["env"] == {
        environment.TOKEN_ENV: "${user_config.service_token}",
        environment.URL_ENV: "${user_config.service_url}",
        environment.ALLOW_HTTP_ENV: "${user_config.allow_http}",
        mcp_config.variable("attach_urls"): "${user_config.attach_urls}",
        mcp_config.variable("as_file_bytes"): "3000000",
    }
    assert "privacy_policies" not in manifest


def test_a_file_of_the_bundles_bound_fits_one_result_of_claude_desktop() -> None:
    """Claude Desktop took 4 MiB in one result (2026-12-23), the file as
    base64, a third more, beside the text of the answer. A larger file
    the server refuses itself, and its description names the bound."""
    env = _manifest()["server"]["mcp_config"]["env"]
    bound = int(env[mcp_config.variable("as_file_bytes")])
    assert -(-bound // 3) * 4 + 64 * 1024 < 4 * 1024 * 1024
    assert 1 <= bound <= TokenSettings.model_fields["as_file_bytes"].default


def test_the_staged_bundle_pins_the_package_on_pypi(tmp_path: Path) -> None:
    build, project = _build(), project_of(MCP)
    target = tmp_path / "bundle"
    build.stage(target)
    assert sorted(p.name for p in target.iterdir()) == [
        "LICENSE",
        "README.md",
        "icon.png",
        "manifest.json",
        "pyproject.toml",
        "server.py",
    ]
    staged = tomllib.loads((target / "pyproject.toml").read_text("utf-8"))
    assert staged["project"]["dependencies"] == [
        f"{project['name']}=={project['version']}"
    ]
    assert staged["project"]["requires-python"] == project["requires-python"]
    uv = staged["tool"]["uv"]
    assert set(uv) == {"package", "constraint-dependencies"}
    assert uv["package"] is False
    icon = (target / "icon.png").read_bytes()
    assert icon == (ROOT / "assets" / "brand" / "icon.png").read_bytes()
    assert (target / _manifest()["icon"]).is_file()


# The Pythons and systems a bundle is started on.
PLACES = [
    {"python_version": python, "python_full_version": f"{python}.0", **system}
    for python in ("3.11", "3.12", "3.13", "3.14", "3.15")
    for system in (
        {"sys_platform": "win32", "platform_system": "Windows"},
        {"sys_platform": "darwin", "platform_system": "Darwin"},
        {"sys_platform": "linux", "platform_system": "Linux"},
    )
]


def _constraints(pyproject: str) -> list[Requirement]:
    held = tomllib.loads(pyproject)["tool"]["uv"]["constraint-dependencies"]
    return [Requirement(need) for need in held]


def _held(needs: list[Requirement], place: dict[str, str]) -> dict[str, str]:
    """The version each package is held to at a place, and never two."""
    found = [n for n in needs if n.marker is None or n.marker.evaluate(place)]
    assert len({n.name for n in found}) == len(found), place
    return {n.name: str(n.specifier).removeprefix("==") for n in found}


def test_the_staged_bundle_locks_the_versions_the_repository_tested() -> None:
    """Every package the MCP server needs, and what is beneath it, at a
    version of the repository's uv.lock. Without that a release of the
    hour before would be frozen into the bundle."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))["package"]
    tested = {(p["name"], p["version"]) for p in lock if "registry" in p["source"]}
    direct = {Requirement(need).name for need in project_of(MCP)["dependencies"]}
    needs = _constraints(_build().pyproject())
    for place in PLACES:
        held = _held(needs, place)
        assert held.items() <= tested
        assert {name for name in direct if "benethos" not in name} <= held.keys()
        # Beneath httpx, and beneath jsonschema beneath mcp.
        assert {"httpcore", "rpds-py"} <= held.keys()


# A lock of one package of the workspace, whose dependency left Python 3.11
# with its newest version.
TWO_VERSIONS = """version = 1
requires-python = ">=3.11"
resolution-markers = ["python_full_version >= '3.12'", "python_full_version < '3.12'"]

[[package]]
name = "ours"
version = "1.0"
source = { virtual = "." }
dependencies = [
    { name = "left", version = "1.0", source = { registry = "https://pypi.org/simple" }, marker = "python_full_version < '3.12'" },
    { name = "left", version = "2.0", source = { registry = "https://pypi.org/simple" }, marker = "python_full_version >= '3.12'" },
]

[[package]]
name = "left"
version = "1.0"
source = { registry = "https://pypi.org/simple" }
resolution-markers = ["python_full_version < '3.12'"]

[[package]]
name = "left"
version = "2.0"
source = { registry = "https://pypi.org/simple" }
resolution-markers = ["python_full_version >= '3.12'"]
"""  # noqa: E501


def test_a_package_locked_in_two_versions_keeps_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rpds-py left Python 3.11 on 2026-12-24. With the newer version alone
    the bundle finds no solution for 3.11, and the release ends there."""
    (tmp_path / "uv.lock").write_text(TWO_VERSIONS, "utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "ours"\nversion = "1.0"\nrequires-python = ">=3.11"\n'
        'dependencies = ["left"]\n',
        "utf-8",
    )
    build = _build()
    monkeypatch.setattr(build, "REPOSITORY", tmp_path)
    needs = [Requirement(need) for need in build.locked("ours")]
    held = {p["python_version"]: _held(needs, p)["left"] for p in PLACES}
    assert held.pop("3.11") == "1.0"
    assert set(held.values()) == {"2.0"}


def test_the_job_starts_the_bundle_before_it_packs_it() -> None:
    """With the lock it just made, and an environment beside the folder,
    which is packed as it is."""
    job = workflow_job("mcpb-bundle")
    locked = job.index("--refresh-package benethos-mailbox-mcp")
    started = job.index("--frozen server.py --version")
    packed = job.index("benethos-hub/.github/actions/publish/mcpb@main")
    assert locked < started < packed
    step = job[job.rindex("- name:", 0, started) : started]
    assert "UV_PROJECT_ENVIRONMENT: ${{ runner.temp }}/bundle-environment" in step


def test_the_job_packs_after_the_upload_and_attaches_twice() -> None:
    """Staged and locked against PyPI here, then packed, checked against
    its version and attached twice by the action publish/mcpb."""
    job = workflow_job("mcpb-bundle")
    assert re.search(r"^    needs: \[pypi-mcp\]$", job, re.M)
    assert "contents: write" in job and "persist-credentials: false" in job
    staged = job.index("uv run --no-project .github/publish/mcpb/build.py")
    locked = job.index("--refresh-package benethos-mailbox-mcp")
    packed = job.index("benethos-hub/.github/actions/publish/mcpb@main")
    assert staged < locked < packed
    # The lock is made here, used on install.
    assert "--frozen" not in job[:locked]
    assert f"name: {project_of(MCP)['name']}\n" in job


def test_each_attempt_asks_pypi_again_for_every_package_of_the_release() -> None:
    """A retry that reads a package of this release from uv's cache sees
    the answer from before its upload again (0.7.3, 0.7.4)."""
    job = workflow_job("mcpb-bundle")
    lock = job[job.index("uv lock") : job.index("exit 0")]
    for package in ("mcp", "client", "common"):
        assert f"--refresh-package benethos-mailbox-{package}" in lock
