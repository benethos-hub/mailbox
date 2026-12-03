"""Stalwart of the live setup: its address, its port for IMAP over TLS,
a context that trusts the setup's test CA, and JMAP as its
administrator."""

from __future__ import annotations

import base64
import json
import ssl
import urllib.request
from pathlib import Path
from typing import Any

from .settings import LIVE

STALWART = "http://127.0.0.1:38080"
IMAPS_PORT = 38993
SECRETS = LIVE / "secrets"
TEST_CA = SECRETS / "tls" / "ca.pem"


def test_ca_context(path: Path = TEST_CA) -> ssl.SSLContext:
    """A context that trusts the local test CA at ``path`` alone. Its
    certificates lack what the strict checks of newer Python ask for, so
    that check is off for this context only."""
    context = ssl.create_default_context(cafile=str(path))
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def admin_jmap(*calls: list[Any]) -> list[Any]:
    """The answers of Stalwart's JMAP to ``calls``, asked as the
    administrator of the setup."""
    user, _, password = (
        (SECRETS / "stalwart-admin").read_text("utf-8").strip().partition(":")
    )
    body = json.dumps(
        {
            "using": ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            "methodCalls": list(calls),
        }
    ).encode()
    request = urllib.request.Request(f"{STALWART}/jmap/", body, method="POST")
    basic = base64.b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {basic}")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as answer:
        found: list[Any] = json.load(answer)["methodResponses"]
    return found
