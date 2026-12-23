"""The TLS context of the clients: one for the process. Each holds the
CAs anew, some hundred KiB, and a program such as the MCP server holds a
client per caller."""

from __future__ import annotations

import os
import ssl
from functools import lru_cache

import httpx

# What httpx reads the CAs from in place of its own, where it trusts the
# environment.
_CAS = ("SSL_CERT_FILE", "SSL_CERT_DIR")


def shared_context(trust_env: bool) -> ssl.SSLContext:
    """The context httpx makes by itself for a client with ``trust_env``.
    Nobody changes it."""
    return _context(trust_env, *(os.environ.get(name) for name in _CAS))


@lru_cache(maxsize=2)
def _context(trust_env: bool, file: str | None, folder: str | None) -> ssl.SSLContext:
    """Kept for the CAs the environment names, which httpx reads itself."""
    return httpx.create_ssl_context(trust_env=trust_env)
