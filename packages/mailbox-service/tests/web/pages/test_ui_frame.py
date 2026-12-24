"""The configuration UI: the frame, static files, colours and templates."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service import __version__
from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.web.pages.session import COOKIE
from benethos_mailbox_service.web.pages.templates import STATIC_DIR, TEMPLATE_DIR

from ...conftest import CHEAP, browser_admin, browser_user
from ...ui_helpers import post, sign_in, try_sign_in

# --- the frame ------------------------------------------------------------------------


def test_the_sidebar_shows_what_the_user_may_open(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(services, Grant(accounts=[account_id], allow=["mail.read"])),
    )
    page = app_client.get("/ui").text
    assert 'href="/ui/mail"' in page
    for hidden in ("/ui/accounts", "/ui/sends", "/ui/users", "/ui/roles"):
        assert f'href="{hidden}"' not in page, hidden
    assert ">Service<" not in page
    # Without users.read the own page is there all the same.
    assert "Signed in as <strong>browser-" in page and "Your page</a>" in page


def test_the_entries_open_from_a_button_without_a_script(ui: TestClient) -> None:
    page = ui.get("/ui").text
    menu = page.split('<details class="nav-menu">', 1)[1].split("</details>", 1)[0]
    assert '<summary class="nav-button">' in menu
    assert '<nav class="nav" aria-label="Main">' in menu
    assert 'href="/ui/accounts"' in menu


def test_the_admin_sees_every_entry_and_its_own_page(ui: TestClient) -> None:
    page = ui.get("/ui/users").text
    for entry in ("/ui/accounts", "/ui/sends", "/ui/users", "/ui/roles"):
        assert f'href="{entry}"' in page, entry
    assert 'href="/ui/users" class="active" aria-current="page"' in page
    assert "Signed in as <strong>admin</strong>" in page
    assert re.search(
        r'<a class="item" href="/ui/users/usr_\w+">.*? Your page</a>', page
    )


def test_security_headers_on_the_ui_only(ui: TestClient, client: TestClient) -> None:
    page = ui.get("/ui")
    policy = page.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert page.headers["cache-control"] == "no-store"
    assert "content-security-policy" not in client.get("/v1/me").headers


def test_static_files_are_kept_and_asked_again(ui: TestClient) -> None:
    first = ui.get("/ui/static/css/app.css")
    assert first.headers["cache-control"] == "no-cache"
    again = ui.get(
        "/ui/static/css/app.css", headers={"if-none-match": first.headers["etag"]}
    )
    assert again.status_code == 304


def test_no_inline_script(ui: TestClient) -> None:
    page = ui.get("/ui").text
    assert (
        "<script>" not in page and " onsubmit=" not in page and " onclick=" not in page
    )


def test_static_files(app_client: TestClient) -> None:
    for path in (
        "/ui/static/css/app.css",
        "/ui/static/js/app.js",
        "/ui/static/vendor/htmx/htmx.min.js",
    ):
        assert app_client.get(path).status_code == 200, path


def test_htmx_is_told_what_it_no_longer_assumes(ui: TestClient) -> None:
    """htmx 4 hands an attribute down only when asked to, and brings its own
    style for the indicator unless told not to. It swaps the page of an error
    into the part that asked, unless told that no error is swapped. Nothing
    here runs the script, so the names are held to what the version expects."""
    page = ui.get("/ui").text
    assert "<body hx-headers:inherited=" in page
    config = re.search(r"""name="htmx-config" content='([^']+)'""", page)
    assert config is not None
    assert json.loads(config[1]) == {
        "includeIndicatorCSS": False,
        "noSwap": [204, 304, "4xx", "5xx"],
    }


def test_the_note_on_htmx_names_the_version_beside_it() -> None:
    folder = STATIC_DIR / "vendor/htmx"
    note = (folder / "README.md").read_text(encoding="utf-8")
    named = re.match(r"htmx (\d+\.\d+\.\d+),", note)
    assert named is not None
    script = (folder / "htmx.min.js").read_text(encoding="utf-8")
    assert f'"{named.group(1)}"' in script


def test_errors_in_the_ui_are_pages(ui: TestClient, client: TestClient) -> None:
    missing = ui.get("/ui/nothing-here")
    assert missing.status_code == 404
    assert "text/html" in missing.headers["content-type"]
    assert client.get("/v1/nothing-here").json()["error"]["code"] == "not_found"


def _foot(page: str) -> str:
    return page[page.index("<footer>") : page.index("</footer>")]


def test_the_foot_names_the_version_to_a_signed_in_caller_alone(
    app_client: TestClient, ui: TestClient
) -> None:
    missing = app_client.get("/ui/nothing-here")
    assert missing.status_code == 404
    assert __version__ not in missing.text
    assert "benethos-mailbox-service · Times in" in _foot(missing.text)
    assert f"benethos-mailbox-service {__version__} · " in _foot(ui.get("/ui").text)


def test_an_incomplete_form_is_a_page(app_client: TestClient) -> None:
    answer = app_client.get("/ui/login", params={"minutes": "soon"})
    assert answer.status_code == 400
    assert "Incomplete form" in answer.text


def test_the_sign_in_page_takes_a_next_urlsplit_cannot_read(
    app_client: TestClient,
) -> None:
    answer = app_client.get("/ui/login", params={"next": "//["})
    assert answer.status_code == 200
    assert 'name="password"' in answer.text


def test_the_ui_is_not_in_the_contract(client: TestClient) -> None:
    assert not [p for p in client.get("/v1/openapi.json").json()["paths"] if "/ui" in p]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/ui/accounts?x=1", "/ui/accounts?x=1"),
        ("/ui", "/ui"),
        ("https://evil.example/ui/x", "/ui/fallback"),
        ("//evil.example/ui", "/ui/fallback"),
        ("/uievil", "/ui/fallback"),
        ("/v1/me", "/ui/fallback"),
        ("", "/ui/fallback"),
        (None, "/ui/fallback"),
        # A browser resolves these before it asks the server.
        ("/ui/../v1/me", "/ui/fallback"),
        ("/ui/..", "/ui/fallback"),
        ("/ui/..//evil.example/", "/ui/fallback"),
        ("/ui/./accounts", "/ui/fallback"),
        ("/ui/%2e%2e/v1/me", "/ui/fallback"),
        ("/ui/.%2E/v1/me", "/ui/fallback"),
        ("/ui/..%2fv1", "/ui/fallback"),
        ("/ui/..\\v1", "/ui/fallback"),
        ("/ui/\t../\t/evil.example/", "/ui/fallback"),
        # Dots that name no step up stay.
        ("/ui/accounts/a..b/mail?folder=..", "/ui/accounts/a..b/mail?folder=.."),
        # Hosts urlsplit cannot read.
        ("//[", "/ui/fallback"),
        ("//evil＃.com/ui", "/ui/fallback"),
    ],
)
def test_only_local_paths_after_a_form(value: str | None, expected: str) -> None:
    from benethos_mailbox_service.web.pages.templates import local_path

    assert local_path(value, "/ui/fallback") == expected


@pytest.mark.parametrize(
    ("path", "location"),
    [
        ("/ui/accounts/acc_1?x=1", "/ui/accounts/acc_1?x=1"),
        # An account id in the URL may be "..", as %2e%2e.
        ("/ui/accounts/..", "/ui"),
        ("//evil.example/", "/ui"),
    ],
)
def test_back_stays_in_the_ui(path: str, location: str) -> None:
    from starlette.requests import Request

    from benethos_mailbox_service.web.pages.templates import back

    scope = {"type": "http", "path": "/ui/x", "query_string": b"", "headers": []}
    assert back(Request(scope), path).headers["location"] == location


def test_page_links_carry_the_query_and_quote_the_cursor() -> None:
    from starlette.requests import Request

    from benethos_mailbox_service.web.pages.templates import page_links

    def request(query: str) -> Request:
        return Request(
            {
                "type": "http",
                "path": "/ui/x",
                "query_string": query.encode(),
                "headers": [],
            }
        )

    more, first = page_links(request("q=a"), "c+d/e=")
    assert more == "/ui/x?q=a&cursor=c%2Bd%2Fe%3D" and first is None
    more, first = page_links(request("q=a&cursor=old"), None)
    assert more is None and first == "/ui/x?q=a"
    assert page_links(request("cursor=old"), None) == (None, "/ui/x")


def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-f]{6});", block))


def _contrast(a: str, b: str) -> float:
    def luminance(colour: str) -> float:
        parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (
            p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts
        )
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_every_text_colour_is_readable_on_its_backgrounds() -> None:
    """WCAG AA for small text, 4.5:1, in light and in dark mode."""
    from benethos_mailbox_service.web.pages.templates import STATIC_DIR

    css = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")
    light = _tokens(css[: css.index("@media (prefers-color-scheme: dark)")])
    dark = {**light, **_tokens(css[css.index("@media (prefers-color-scheme: dark)") :])}
    texts = ("text", "text-muted", "text-faint", "accent", "ok", "bad", "warn")
    pairs = [(t, b) for t in texts for b in ("bg", "surface", "surface-2")] + [
        ("on-accent", "accent"),
        ("on-accent", "bad"),
        ("accent", "accent-soft"),
        ("ok", "ok-soft"),
        ("bad", "err-soft"),
        ("warn", "warn-soft"),
    ]
    for mode, tokens in (("light", light), ("dark", dark)):
        for text, background in pairs:
            ratio = _contrast(tokens[text], tokens[background])
            assert ratio >= 4.5, f"{mode}: {text} on {background} is {ratio:.2f}:1"


@pytest.mark.parametrize(
    ("page", "back"),
    [
        ("/ui/accounts/new", "/ui/accounts"),
        ("/ui/users/new", "/ui/users"),
        ("/ui/roles/new", "/ui/roles"),
        ("/ui/webhooks/new", "/ui/webhooks"),
        ("/ui/accounts/{account_id}/compose", "/ui/accounts/{account_id}/mail"),
    ],
)
def test_every_editor_has_a_way_back(
    ui: TestClient, account_id: str, page: str, back: str
) -> None:
    """docs/mailbox-service/UI.md 4.3: an editor page has Cancel back where it came
    from."""
    text = ui.get(page.format(account_id=account_id)).text
    assert (
        f'<a class="btn" href="{back.format(account_id=account_id)}">Cancel</a>' in text
    )


def test_every_primary_action_has_an_icon() -> None:
    """docs/mailbox-service/UI.md 7: the primary action of a page keeps its word, with
    an icon beside it."""
    bare = []
    for template in sorted((TEMPLATE_DIR / "pages").glob("*.html")):
        text = template.read_text(encoding="utf-8")
        for button in re.findall(r"<button[^>]*primary[^>]*>.*?</button>", text):
            if "icon(" not in button:
                bare.append(f"{template.name}: {button}")
    assert not bare, bare


def test_every_batch_bar_looks_alike() -> None:
    """docs/mailbox-service/UI.md 4.1: one bar above the table for what is ticked, the
    same on every list."""
    odd = []
    for template in sorted((TEMPLATE_DIR / "pages").glob("*.html")):
        text = template.read_text(encoding="utf-8")
        for said in re.finditer(r"<(label|span)([^>]*)>Ticked \w+<", text):
            bars = re.findall(r"<(?:form|div)\b[^>]*>", text[: said.start()])
            if 'class="label"' not in said.group(2) or "batch-bar" not in bars[-1]:
                odd.append(f"{template.name}: {said.group(0)}")
    assert not odd, odd


def test_every_class_a_template_names_is_styled() -> None:
    """A class without a rule in app.css is a leftover or a typo, as the
    hidden "Select" heading of the mail list once was."""
    css = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")
    styled = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))
    unstyled = set()
    for template in TEMPLATE_DIR.rglob("*.html"):
        text = template.read_text(encoding="utf-8")
        # Only fixed classes: one computed by the template is left out.
        for names in re.findall(r'class="([^"{}]*)"', text):
            unstyled |= {
                f"{template.name}: {n}" for n in names.split() if n not in styled
            }
    assert not unstyled, sorted(unstyled)


def test_no_colour_stands_outside_the_tokens() -> None:
    """A colour written where it is used has one value for both modes
    (docs/mailbox-service/ui/look.md)."""
    css = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")
    rules = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules = re.sub(r"(?::root|::backdrop) \{[^}]*\}", "", rules)
    found = re.findall(r":[^;{}]*(?:#[0-9a-f]{3,8}\b|\b(?:rgb|hsl)a?\()[^;]*;", rules)
    assert found == []


def test_no_template_marks_text_as_safe() -> None:
    """Everything a page shows is escaped. Markup a card needs comes from a
    macro, never from a string marked safe."""
    marked = [
        template.name
        for template in TEMPLATE_DIR.rglob("*.html")
        if re.search(r"\|\s*safe\b", template.read_text(encoding="utf-8"))
    ]
    assert marked == []


# --- the account menu and the folded sidebar (docs/mailbox-service/UI.md 3)
# ----------------------


def test_the_account_menu_holds_what_is_personal(ui: TestClient) -> None:
    page = ui.get("/ui").text
    menu = page[page.index('<details class="account-menu">') :]
    menu = menu[: menu.index("</details>")]
    assert '<span class="avatar" aria-hidden="true">A</span>' in menu
    for link in ('href="/ui/users/usr_', 'href="/ui/second-factor"', 'href="/ui/docs"'):
        assert link in menu, link
    # The password, the time zone and the addresses are on the own page.
    for gone in ("/ui/password", "/ui/time-zone", "/ui/attach-urls"):
        assert f'href="{gone}"' not in menu, gone
    # Signing out stays a form that posts, with the CSRF token.
    assert '<form method="post" action="/ui/logout">' in menu
    assert 'name="csrf_token"' in menu


def test_the_sidebar_folds_by_the_viewers_choice(ui: TestClient) -> None:
    page = ui.get("/ui").text
    head = page[: page.index("</head>")]
    # Read before the page is drawn, so a folded sidebar stays folded.
    assert '<script src="/ui/static/js/early.js"></script>' in head
    assert 'data-fold title="Fold the sidebar" aria-label="Fold the sidebar"' in page
    early = (STATIC_DIR / "js" / "early.js").read_text(encoding="utf-8")
    assert "try {" in early and "localStorage" in early
    assert "localStorage" in (STATIC_DIR / "js" / "app.js").read_text(encoding="utf-8")


def test_mail_search_starts_in_its_search_field(ui: TestClient) -> None:
    page = ui.get("/ui/mail").text
    assert "<h1>Mail search</h1>" in page
    assert 'href="/ui/mail" class="active" aria-current="page"' in page
    assert re.search(r'<input class="grow" name="q"[^>]* autofocus />', page)


def _busy(page: str, tag: str, marker: str) -> bool:
    """Whether the ``tag`` that holds ``marker`` says it takes long."""
    found = re.search(rf"<{tag}\b[^>]*{re.escape(marker)}[^>]*>", page)
    assert found, f"no {tag} with {marker}"
    return " data-busy" in found[0]


def test_the_forms_that_take_long_say_so(ui: TestClient, account_id: str) -> None:
    """Connect, Verify, Look in the mailbox, Send and Sign in carry
    ``data-busy``, which busy.js reads on every page (pages.md 4.7)."""
    assert ui.get("/ui/static/js/busy.js").status_code == 200
    # The Connect form, shown again: here the keys do not exist yet.
    fields = {
        "email": "x@example.org",
        "provider": "memory",
        "host": "imap.example.org",
    }
    fields["password"] = "typed-here"
    connect = post(ui, "/ui/accounts", fields).text
    assert _busy(connect, "form", 'action="/ui/accounts"')
    account = ui.get(f"/ui/accounts/{account_id}").text
    assert _busy(account, "form", f'action="/ui/accounts/{account_id}/verify"')
    assert _busy(account, "a", "?suggest=1")
    compose = ui.get(f"/ui/accounts/{account_id}/compose").text
    assert _busy(compose, "form", 'enctype="multipart/form-data"')
    assert '<script src="/ui/static/js/busy.js" defer></script>' in compose
    # A form that is quick says nothing.
    assert not _busy(account, "form", f'action="/ui/accounts/{account_id}/delete"')


def test_sign_in_takes_long_too(app_client: TestClient) -> None:
    page = app_client.get("/ui/login").text
    assert _busy(page, "form", 'action="/ui/login"')
    assert '<script src="/ui/static/js/busy.js" defer></script>' in page


def _form_of(page: str, action: str) -> str:
    found = re.search(rf'<form [^>]*action="{re.escape(action)}"[^>]*>', page)
    assert found, f"no form to {action}"
    return found[0]


def test_an_editor_says_when_it_holds_what_was_typed(
    ui: TestClient, account_id: str
) -> None:
    """The editors ask before they are left, and know when the page
    brought what was typed and is not stored (pages.md 4.7)."""
    fresh = _form_of(ui.get("/ui/users/new").text, "/ui/users")
    assert " data-unsaved" in fresh and " data-typed" not in fresh
    refused = post(ui, "/ui/users", {"name": "", "grants": "0"}).text
    assert " data-typed" in _form_of(refused, "/ui/users")
    compose = ui.get(f"/ui/accounts/{account_id}/compose").text
    assert " data-unsaved" in _form_of(compose, f"/ui/accounts/{account_id}/compose")


@pytest.mark.parametrize(
    ("folder", "nul"), [("/ui/static", 404), ("/ui/docs/static", 400)]
)
def test_a_name_no_system_holds_is_no_file(
    ui: TestClient, folder: str, nul: int
) -> None:
    """Windows refuses to look up a name of thousands of characters. The
    files of the documentation ask for a sign-in, and a signed-in request
    with a NUL in its path is refused before its route."""
    for name in ("a" * 5000, "..%5C..%5Cx", "nul"):
        assert ui.get(f"{folder}/{name}").status_code == 404, name[:20]
    assert ui.get(f"{folder}/%00").status_code == nul


@pytest.mark.parametrize(
    ("public_url", "secure"),
    [
        ("https://mail.example.org", True),
        ("http://mail.example.org", False),
        (None, False),
    ],
)
def test_the_cookies_are_secure_where_the_public_address_is(
    public_url: str | None, secure: bool
) -> None:
    """Behind a proxy the service does not name, a request comes as http.
    A browser at the public address holds the cookie, so it signs in."""
    settings = Settings(storage="memory", public_url=public_url)
    services = build_services(settings, password_hasher=CHEAP, oauth_clients={})
    app = create_app(settings, services)
    plain = TestClient(app).get("/ui/login").headers["set-cookie"]
    assert ("; Secure" in plain) is secure
    opened = TestClient(app, base_url=public_url or "http://testserver")
    answer = try_sign_in(opened, *browser_admin(services))
    cookies = answer.headers.get_list("set-cookie")
    [held] = [cookie for cookie in cookies if cookie.startswith(f"{COOKIE}=")]
    assert ("; Secure" in held) is secure
    assert opened.get("/ui", follow_redirects=False).status_code == 200
