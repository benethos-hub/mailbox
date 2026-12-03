"""Stalwart of the live setup: its address, its ports for IMAP and SMTP
over TLS, a context that trusts the setup's test CA, JMAP as its
administrator, and a fresh password of an account."""

from __future__ import annotations

import base64
import json
import secrets
import ssl
import urllib.request
from pathlib import Path
from typing import Any

from .settings import LIVE

STALWART = "http://127.0.0.1:38080"
IMAPS_PORT = 38993
SMTPS_PORT = 38465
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


def fresh_password(name: str) -> str:
    """A new password of the account ``name`` of Stalwart, set as its
    administrator over JMAP: the setup keeps none for books@agents.test.
    Never for agents@agents.test, whose password the service holds."""

    def call(*calls: list[object]) -> dict[str, object]:
        found: dict[str, object] = admin_jmap(*calls)[0][1]
        return found

    listed = call(["x:Account/get", {"ids": None}, "a"])["list"]
    assert isinstance(listed, list)
    account = next(a["id"] for a in listed if a.get("name") == name)
    fresh = secrets.token_urlsafe(24)
    secret = {"0": {"@type": "Password", "secret": fresh}}
    done = call(["x:Account/set", {"update": {account: {"credentials": secret}}}, "u"])
    if not done.get("updated"):
        raise AssertionError(f"Stalwart did not set the password of {name}")
    return fresh
