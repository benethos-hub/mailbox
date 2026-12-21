"""An app connects in a real browser (CONCEPT 7.9): from the app to the
sign-in of the UI with a code, back to the consent, and out to the app,
with no break of the content security policy. The authorization server
in memory, its addresses answered by the browser's routes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from urllib.parse import urlsplit

from playwright.sync_api import Page, Route, expect

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.connect import MemoryAuthorizationServer
from benethos_mailbox_service.data.connect.memory import SERVER
from benethos_mailbox_service.data.secrets import totp

from ..clocks import Clock
from ..conftest import ADMIN, CHEAP, browser_admin
from .conftest import apart, served, sign_in, violations

MCP = "https://mcp.example.org/mcp"
SECRET = "correct horse battery staple"
START = datetime(2026, 10, 9, 12, 0, 5, tzinfo=UTC)
BACK = "https://claude.ai/api/mcp/auth_callback"


def test_an_app_connects_through_the_sign_in_with_a_code(
    page: Page, master_key: None
) -> None:
    clock = Clock(START)

    def code_of(secret: bytes) -> str:
        return totp.code(secret, totp.step_of(clock()))

    server = MemoryAuthorizationServer()
    server.register("Claude", (BACK,), "app-1")
    # A browser new to the service counts every request against its
    # address until it signed in, its files among them: about 17 here.
    # A person refills the 15 at once while typing, this test does not.
    settings = Settings(
        storage="memory",
        sync_interval=0,
        connect_resources=[MCP],
        rate_limit_anonymous_per_minute=120,
    )
    services = build_services(
        settings, password_hasher=CHEAP, clock=clock, authorization=server
    )
    services.vault.initialize()

    async def ready() -> bytes:
        """Anna, with a password and an authenticator app."""
        user = services.users.create_user(ADMIN, "Anna", [], [], ui_sign_in=True)
        await services.auth.passwords.set(user.id, "Anna", SECRET, must_change=False)
        access = services.auth.access_of(user.id)
        assert access is not None
        begun = await services.totp.begin(access, "Phone", SECRET, "", None)
        services.totp.confirm(access, begun.name, begun.secret, code_of(begun.secret))
        return begun.secret

    secret = apart(asyncio.run, ready())
    # The code of setup is taken: the sign-in needs the next one.
    clock.tick(seconds=totp.STEP_SECONDS)
    seen: list[str] = []
    with served(settings, services) as base:

        def to_service(route: Route) -> None:
            query = urlsplit(route.request.url).query
            # The server sends the browser on to the consent of the service.
            on = f"{base}/ui/connect/consent?{query}"
            route.fulfill(
                status=200,
                content_type="text/html",
                body=f'<meta http-equiv="refresh" content="0;url={on}">',
            )

        def at_the_app(route: Route) -> None:
            seen.append(route.request.url)
            route.fulfill(status=200, content_type="text/html", body="<p>Back.</p>")

        page.route(f"{SERVER}/**", to_service)
        page.route("https://claude.ai/**", at_the_app)
        challenge = server.start_sign_in("app-1", (MCP,))
        page.goto(f"{base}/ui/connect/login?login_challenge={challenge}")
        page.fill("#f-name", "Anna")
        page.fill("#f-password", SECRET)
        page.click('form[action="/ui/login"] button[type="submit"]')
        page.wait_for_url(f"{base}/ui/login/code")
        page.fill("#f-login-totp", code_of(secret))
        page.click('form[action="/ui/login/code"] button[type="submit"]')
        page.wait_for_url(lambda url: "/ui/connect/allow" in url)
        expect(page.get_by_text("The app calls itself")).to_be_visible()
        assert violations(page) == []
        page.click('button[value="allow"]')
        page.wait_for_url(lambda url: url.startswith("https://claude.ai/"))
        expect(page.get_by_text("Back.")).to_be_visible()
    assert seen == [f"{BACK}?code=issued"]
    assert [(app, audience) for _, app, audience in server.accepted] == [
        ("app-1", (MCP,))
    ]


def test_a_connected_app_is_ended_on_the_users_page(
    page: Page, master_key: None
) -> None:
    server = MemoryAuthorizationServer()
    server.register("Claude", (BACK,), "app-1")
    settings = Settings(
        storage="memory",
        sync_interval=0,
        connect_resources=[MCP],
        connect_second_factor=False,
    )
    services = build_services(settings, password_hasher=CHEAP, authorization=server)
    user = services.users.create_user(ADMIN, "Anna", [], [], ui_sign_in=True)
    consent = server.start_consent("app-1", user.id)
    apart(asyncio.run, server.accept_consent(consent, ("mail",), (MCP,)))
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/{user.id}?tab=access")
        expect(page.get_by_role("heading", name="Connected apps")).to_be_visible()
        page.get_by_role("button", name="End Claude").click()
        dialog = page.locator("dialog#confirm")
        expect(dialog).to_be_visible()
        page.click("#confirm-ok")
        expect(page.get_by_text("Connection to Claude ended.")).to_be_visible()
        expect(page.get_by_text("No app connected.")).to_be_visible()
        assert violations(page) == []
    assert apart(asyncio.run, server.connections(user.id)) == []
