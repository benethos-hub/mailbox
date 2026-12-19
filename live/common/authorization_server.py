"""The test authorization server of our own
(containers/test-authorization-server/) as an app meets it: registered,
a sign-in with PKCE followed as a browser follows it, the token taken.
It sends browsers to a service on ``PORT``, so one check of it runs at
a time. No token, code or challenge is printed."""

from __future__ import annotations

import base64
import hashlib
import html
import re
import secrets
import sys
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

# Where its compose file sends browsers: the service of the check.
PORT = 34480
SERVICE = f"http://127.0.0.1:{PORT}"
PUBLIC = "http://127.0.0.1:34444"
ADMIN = "http://127.0.0.1:34445"
REFRESH = re.compile(r'content="0;url=([^"]+)"')
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')


def register(name: str, redirect: str) -> dict[str, Any]:
    answer = httpx.post(
        f"{PUBLIC}/oauth2/register",
        json={
            "client_name": name,
            "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "offline_access",
        },
        timeout=30,
    )
    answer.raise_for_status()
    return dict(answer.json())


class Way:
    """One sign-in of an app, followed as a browser follows it: the
    pages of the service send it on by a refresh, the authorization
    server by a redirect. Stops at the app's own address. ``service`` is
    where a page of the service sends it on with a path alone."""

    def __init__(
        self,
        browser: httpx.Client,
        app: dict[str, Any],
        redirect: str,
        service: str = SERVICE,
    ):
        self.browser = browser
        self.service = service
        self.app = app
        self.redirect = redirect
        self.verifier = secrets.token_urlsafe(48)
        self.state = secrets.token_urlsafe(16)
        self.pages: list[str] = []
        # The challenges seen on the way, never printed.
        self.challenges: dict[str, str] = {}

    def start(self) -> str:
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(self.verifier.encode()).digest()
        ).rstrip(b"=")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.app["client_id"],
                "redirect_uri": self.redirect,
                "scope": "offline_access",
                "state": self.state,
                "code_challenge": challenge.decode(),
                "code_challenge_method": "S256",
            }
        )
        return self.follow(f"{PUBLIC}/oauth2/auth?{query}")

    def follow(self, url: str) -> str:
        """Goes on until the app's address, or a page of the service that
        sends nowhere: the one returned."""
        for _ in range(20):
            if url.startswith(self.redirect):
                return url
            for key, value in parse_qs(urlsplit(url).query).items():
                if key.endswith("_challenge"):
                    self.challenges[key] = value[0]
            answer = self.browser.get(url, follow_redirects=False)
            if answer.is_redirect:
                url = str(answer.next_request.url) if answer.next_request else ""
                continue
            on = REFRESH.search(answer.text)
            if on is None:
                self.pages.append(answer.text)
                return str(answer.url)
            url = html.unescape(on.group(1))
            if url.startswith("/"):
                url = self.service + url
        sys.exit("connect: the way did not end")

    def allow(self, page_url: str) -> str:
        page = self.pages[-1]
        found = re.search(r'name="consent_challenge" value="([^"]+)"', page)
        answer = self.browser.post(
            "/ui/connect/allow",
            data={
                "csrf_token": _csrf(page),
                "consent_challenge": html.unescape(found.group(1)) if found else "",
                "decision": "allow",
            },
            follow_redirects=False,
        )
        on = REFRESH.search(answer.text)
        if on is None:
            # A page that sends nowhere, kept as the last one seen.
            self.pages.append(answer.text)
            return page_url
        return self.follow(html.unescape(on.group(1)))

    def token(self, back: str) -> dict[str, Any]:
        query = parse_qs(urlsplit(back).query)
        answer = httpx.post(
            f"{PUBLIC}/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": query["code"][0],
                "redirect_uri": self.redirect,
                "client_id": self.app["client_id"],
                "code_verifier": self.verifier,
            },
            timeout=30,
        )
        answer.raise_for_status()
        return dict(answer.json())


def me(token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    return httpx.get(f"{SERVICE}/v1/me", headers=headers, timeout=30).status_code


def _csrf(page: str) -> str:
    found = CSRF.search(page)
    return found.group(1) if found else ""
