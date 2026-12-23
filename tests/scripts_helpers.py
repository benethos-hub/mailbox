"""The scripts of the repository, which are no package: one loaded as a
module, and the shell that runs the others."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from types import ModuleType


def script_module(name: str, path: Path) -> ModuleType:
    """The script at ``path``, run once as the module ``name``."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def posix_shell() -> str | None:
    """The shell a script or a hook runs with. Git for Windows brings its
    own, which is not on the path of every terminal."""
    found = shutil.which("sh")
    git = shutil.which("git")
    if found is None and git is not None:
        home = Path(git).resolve().parent.parent
        for place in ("bin/sh.exe", "usr/bin/sh.exe"):
            if (home / place).is_file():
                return str(home / place)
    return found
