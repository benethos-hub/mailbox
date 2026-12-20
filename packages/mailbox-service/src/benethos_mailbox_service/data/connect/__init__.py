"""The authorization server of connections (CONCEPT 7.9): the seam
(``base``), cut into what a server can do, and what stands behind it.
``hydra`` is Ory Hydra through its admin API, ``memory`` serves tests
and local development.

Which server is used is chosen in ``assembly/`` alone. The domain and
the web layer know the seam, never a server."""

from __future__ import annotations

from .base import AuthorizationServer, HandsSignIn, KeepsApps, KeepsConnections
from .hydra import HydraAuthorizationServer
from .memory import MemoryAuthorizationServer

__all__ = [
    "AuthorizationServer",
    "HandsSignIn",
    "HydraAuthorizationServer",
    "KeepsApps",
    "KeepsConnections",
    "MemoryAuthorizationServer",
]
