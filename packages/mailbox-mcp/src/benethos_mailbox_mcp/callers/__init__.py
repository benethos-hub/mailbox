"""Who a tool runs for: the caller of a token, the callers of the
per-caller ways, which tokens a way lets in, and the protected
resource of the program oauth."""

from __future__ import annotations

from .caller import (
    IN_SCOPE,
    Caller,
    addresses_of,
    of,
    operations_of,
    serving,
    serving_now,
)
from .protected import Protected, serve_document
from .store import SOON, BusyError, Callers, TokenRefusedError
from .way import Way

__all__ = [
    "BusyError",
    "Caller",
    "Callers",
    "IN_SCOPE",
    "Protected",
    "SOON",
    "TokenRefusedError",
    "Way",
    "addresses_of",
    "of",
    "operations_of",
    "serve_document",
    "serving",
    "serving_now",
]
