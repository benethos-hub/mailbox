"""What the tests of the demos and of the security test read from the
scripts of a folder of containers/: the scripts mounted into the
container tools, and the modules a script imports. What they read from
a compose file is in compose_helpers."""

from __future__ import annotations

import ast
import re
from pathlib import Path


def mounts(folder: Path) -> dict[str, str]:
    """The scripts mounted at /env, by module name, with their source."""
    compose = (folder / "compose.yaml").read_text("utf-8")
    return dict(
        (name, source)
        for source, name in re.findall(r"- (\S+\.py):/env/(\w+)\.py:ro", compose)
    )


def imports(folder: Path, path: str) -> set[str]:
    """The top-level modules a script imports."""
    tree = ast.parse((folder / path).read_text("utf-8"))
    return {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module
    }
