"""Every page of the UI under its content security policy: no inline
script or style, nothing from elsewhere, and every file it loads found.
A page that breaks the policy works in no browser as written."""

from __future__ import annotations

import socket
from collections import deque
from dataclasses import replace
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
from playwright.sync_api import Browser, Error, Page, Response
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Candidate, Discovery, ProviderType
from benethos_mailbox_service.data.protocols import App, OAuthClient
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.providers.gmail.signin import endpoints

from ..conftest import CHEAP, browser_admin, create_account
from .conftest import apart, served, sign_in, violations

# Enough to reach every kind of page from the overview. Links that differ
# in their query alone count once, but for the parameters that choose
# another half of a page: its tab, and mail by threads.
MAX_PAGES = 120
HALVES = ("tab", "view")
# Sign-out ends the session, an OAuth start leaves for the provider.
SKIPPED = ("/ui/logout", "/ui/oauth/")
# WebKit reports style-src-attr at each <select>, from a style of its own:
# a bare <select> on an empty page does it, and the select looks the same
# with the policy and without. Chrome and Firefox report every inline style
# attribute, so WebKit is held to the rest.
WEBKIT_OWN = "style-src-attr"


def test_no_page_breaks_the_policy(
    page: Page,
    browser: Browser,
    settings: Settings,
    services: Services,
) -> None:
    account_id = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    ).id
    # A file of the UI not found. Chrome aborts a stylesheet whose answer
    # is a page of HTML (nosniff), so a failed request counts as well, but
    # only for a file the browser never got. Firefox loads the icon of the
    # tab after the page and aborts it when the crawl moves on.
    missing: list[str] = []
    failed: list[tuple[str, str]] = []
    found: set[str] = set()

    def answered(answer: Response) -> None:
        if "/ui/static/" not in answer.url:
            return
        if answer.status >= 400:
            missing.append(f"{answer.status} {answer.url}")
        else:
            found.add(answer.url)

    page.on("response", answered)
    page.on(
        "requestfailed",
        lambda request: (
            failed.append((str(request.failure), request.url))
            if "/ui/static/" in request.url
            else None
        ),
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        seen, broken = _crawl(page, base, browser.browser_type.name)
    missing.extend(f"{why} {url}" for why, url in failed if url not in found)
    assert f"/ui/accounts/{account_id}" in seen, sorted(seen)
    assert len(seen) >= 15, sorted(seen)
    for tab in ("settings", "rights", "access", "activity"):
        assert any(path.endswith(f"?tab={tab}") for path in seen), sorted(seen)
    assert broken == {}, broken
    assert missing == []


def _crawl(page: Page, base: str, engine: str) -> tuple[set[str], dict[str, list[str]]]:
    """Every page reached by links from the overview, and the violations on
    each that has some."""
    seen: set[str] = set()
    broken: dict[str, list[str]] = {}
    queue = deque(["/ui"])
    while queue and len(seen) < MAX_PAGES:
        href = queue.popleft()
        parts = urlsplit(href)
        halves = [(k, v) for k, v in parse_qsl(parts.query) if k in HALVES]
        path = parts.path + (f"?{urlencode(halves)}" if halves else "")
        if path in seen or path.startswith(SKIPPED):
            continue
        seen.add(path)
        try:
            page.goto(base + href)
        except Error as exc:
            # A link to a file starts a download instead of a page.
            if "Download is starting" in str(exc):
                continue
            raise
        found = [
            v
            for v in violations(page)
            if not (engine == "webkit" and v.startswith(WEBKIT_OWN))
        ]
        if found:
            broken[path] = found
        links: list[str] = page.eval_on_selector_all(
            'a[href^="/ui"]', "links => links.map(link => link.getAttribute('href'))"
        )
        queue.extend(link.split("#")[0] for link in links)
    return seen, broken


class _AtGoogle:
    """The discovery of a mailbox at Google, without a network."""

    async def discover(self, caller: Any, email: str) -> Discovery:
        gmail = Candidate(
            provider=ProviderType.GMAIL,
            name="Gmail",
            credential="oauth",
            oauth_provider="gmail",
            source="preset",
            confirmed=True,
        )
        return Discovery(email=email, domain="gmail.example", candidates=[gmail])


def _refused(request: httpx.Request) -> httpx.Response:
    return httpx.Response(400)


def test_a_sign_in_leaves_for_a_provider_set_while_the_service_runs(
    page: Page, master_key: None
) -> None:
    """A browser holds the redirect after a form to the policy of the
    form's page. The provider is a port of this machine: a route of the
    browser does not see a redirect, so an address elsewhere would be
    asked for real. That the browser connects to it is the answer."""
    settings = Settings(storage="memory", sync_interval=0)
    clients: dict[ProviderType, OAuthClient] = {}
    services = build_services(settings, password_hasher=CHEAP, oauth_clients=clients)
    services.vault.initialize()
    found = replace(services, discovery=cast(Any, _AtGoogle()))
    with (
        served(settings, found) as base,
        socket.create_server(("127.0.0.1", 0)) as provider,
    ):
        sign_in(page, base, *apart(browser_admin, services))
        port = provider.getsockname()[1]
        app = App(
            replace(endpoints(), authorize_url=f"https://127.0.0.1:{port}/auth"),
            "an-id",
            SecretStr("invented"),
        )
        api = ApiClient(transport=httpx.MockTransport(_refused))
        clients[ProviderType.GMAIL] = OAuthClient(app, api)
        page.goto(f"{base}/ui/accounts/new")
        look_up = 'form[action="/ui/accounts/discover"]'
        page.fill(f'{look_up} input[name="email"]', "me@gmail.example")
        page.click(f'{look_up} button[type="submit"]')
        page.click('form[action="/ui/oauth/gmail/start"] button', no_wait_after=True)
        provider.settimeout(5)
        reached, _ = provider.accept()
        reached.close()
