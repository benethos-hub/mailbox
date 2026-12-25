"""Stage the Claude Desktop bundle (.mcpb) of the MCP server.

The bundle is a uv one: Claude Desktop brings uv and Python and installs
what the bundle's pyproject.toml and uv.lock name on the first start. The
MCP server needs the client and the common package of this workspace, so
the bundle does not carry the workspace. Its pyproject.toml pins the MCP
server's version on PyPI instead, and uv.lock is made once that version is
there. What the MCP server needs is held to the versions of the
repository's uv.lock, the ones that were tested:

    uv run --no-project .github/publish/mcpb/build.py <staging dir>
    uv lock --directory <staging dir>

The job mcpb-bundle of publish.yml runs these after the upload to PyPI, and
the organisation's action publish/mcpb packs the staged folder and
attaches it to the release. The manifest is committed as it ships.
tests/test_mcpb.py at the root holds it to the package and runs this
script into a temporary folder. Standard
library and uv only, so it runs without the project's environment.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]
MCP = REPOSITORY / "packages" / "mailbox-mcp"

# Name in the bundle: source in the repository.
FILES = {
    "manifest.json": HERE / "manifest.json",
    "server.py": HERE / "server.py",
    "icon.png": REPOSITORY / "assets" / "brand" / "icon.png",
    "README.md": MCP / "README.md",
    "LICENSE": REPOSITORY / "LICENSE",
}


def locked(package: str) -> list[str]:
    """What ``package`` needs from PyPI, directly or beneath, each at the
    version of the repository's uv.lock, as uv itself reads it. A package
    that dropped an older Python stands there in two versions, each with
    the Pythons it is for. The packages of the workspace are left out:
    they pin each other, and are on PyPI for this release alone."""
    exported = subprocess.run(
        [
            *(os.environ.get("UV", "uv"), "export", "--frozen", "--no-dev"),
            *("--package", package, "--no-emit-workspace", "--no-hashes"),
            *("--no-header", "--no-annotate"),
        ],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return [line.strip() for line in exported.splitlines() if line.strip()]


def pyproject() -> str:
    """The bundle's project: the MCP server of this version from PyPI,
    what it needs at the versions tested, and nothing of its own to
    build."""
    project = tomllib.loads((MCP / "pyproject.toml").read_text("utf-8"))["project"]
    constraints = "".join(
        f"    {json.dumps(need)},\n" for need in locked(project["name"])
    )
    return (
        "[project]\n"
        f'name = "{project["name"]}-bundle"\n'
        f'version = "{project["version"]}"\n'
        f'requires-python = "{project["requires-python"]}"\n'
        f'dependencies = ["{project["name"]}=={project["version"]}"]\n'
        "\n"
        "[tool.uv]\n"
        "package = false\n"
        f"constraint-dependencies = [\n{constraints}]\n"
    )


def stage(target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name, source in FILES.items():
        shutil.copy2(source, target / name)
    (target / "pyproject.toml").write_text(pyproject(), "utf-8", newline="\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: build.py <staging dir>")
    stage(Path(sys.argv[1]))
    print(f"staged the bundle in {sys.argv[1]}", file=sys.stderr)
