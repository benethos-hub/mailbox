"""The files the pages load, served from a folder of the package."""

from __future__ import annotations

import os

from fastapi.staticfiles import StaticFiles


class Files(StaticFiles):
    """A folder of files. A name the system cannot look up, such as one
    of thousands of characters on Windows, is no file: 404, where the
    framework answers 500 with a traceback in the log."""

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        try:
            return super().lookup_path(path)
        except PermissionError:
            raise
        except OSError:
            return "", None
