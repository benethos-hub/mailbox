"""Whether the service answers: ``/health``, open to anyone, and
``/v1/health`` with its version, for a token."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Health:
    status: str


@dataclass(frozen=True, slots=True)
class ServiceHealth:
    """``/v1/health``: whether the service answers, and its version."""

    status: str
    version: str
