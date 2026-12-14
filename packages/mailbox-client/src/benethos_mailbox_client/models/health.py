"""Whether the service answers, and its version: ``/health``, open to
anyone."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Health:
    status: str
    version: str


@dataclass(frozen=True, slots=True)
class ServiceHealth:
    """``/v1/health``: whether the service answers, and its version."""

    status: str
    version: str
