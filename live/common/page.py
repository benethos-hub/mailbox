"""What a live check reads from a page the service renders. Patterns,
not a parser: each one is held to the page it reads by
``tests/test_live_ui_links.py``, so a change of a page shows offline and
not at the next live run.
"""

from __future__ import annotations

import html
import re

# The form of a user id the service gives.
USER_ID = r"usr_[0-9a-f]+"

_TAG = re.compile(r"<(input|textarea)\b([^>]*)>", re.S)
_VALUE = re.compile(r'\bvalue="([^"]*)"')
_SHOWN_ONCE = re.compile(r'<code class="secret"[^>]*>([^<]+)</code>')
_KIND = re.compile(r'<span class="mono">(\w+\.\w+)</span>')


def field(page: str, name: str) -> str | None:
    """The value of the input or the text of the textarea ``name`` on
    ``page``, unescaped, whatever the order of its attributes. None when
    the page has no such field."""
    named = re.compile(rf'\bname="{re.escape(name)}"')
    for tag in _TAG.finditer(page):
        if named.search(tag.group(2)) is None:
            continue
        if tag.group(1) == "textarea":
            end = page.find("</textarea>", tag.end())
            return html.unescape(page[tag.end() : end])
        value = _VALUE.search(tag.group(2))
        return html.unescape(value.group(1)) if value else ""
    return None


def user_link(page: str, ids: str = USER_ID) -> re.Match[str] | None:
    """The first link of a page to a user's page. Group ``path`` is the
    page, group ``id`` the user's id. A link may carry a query, which
    neither group holds."""
    return re.search(rf'href="(?P<path>/ui/users/(?P<id>{ids}))["?]', page)


def shown_once(page: str) -> str | None:
    """The secret a page shows once: a token, a one-time password, the
    key of an authenticator app or the recovery key. None without one."""
    found = _SHOWN_ONCE.search(page)
    return found.group(1) if found else None


def kinds(page: str) -> list[str]:
    """The kinds of activity a page of the audit lists, such as
    ``users.created``, in their order."""
    return _KIND.findall(page)
