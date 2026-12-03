"""Reading a settings file of the live checks: ``live/.env`` and the
files the containers and the scripts keep beside it."""

from __future__ import annotations

from pathlib import Path


def unquoted(value: str) -> str:
    """``value`` without the blanks around it and one pair of quotes that
    encloses it, as a settings file may write it. A quote inside stays."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_env_file(path: Path) -> dict[str, str]:
    """Each ``KEY=value`` line of ``path``, the key and the value without
    the blanks around them and the value without one pair of quotes. A
    line without ``=`` and one that starts with ``#`` are left out, an
    empty value is kept."""
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            found[key.strip()] = unquoted(value)
    return found
