"""The agents' cockpit as the pages of the service: the same look, the
same content security policy kept to by the templates, and sign-ins
counted with the same numbers."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

from .publish_helpers import AGENTS, SERVICE

# What the content security policy of both drops without a word: a script
# or a style in the page itself, a handler or a style as an attribute.
INLINE = re.compile(
    r"<style\b|<script\b(?![^>]*\ssrc=)|\s(?:style|on[a-z]+)\s*=|javascript:", re.I
)


def test_the_stylesheet_of_the_cockpit_is_the_services() -> None:
    """The cockpit of the agents looks like the pages of the service. A
    wheel carries files of its own folder alone, so it holds a copy."""
    service = SERVICE / "src/benethos_mailbox_service/web/pages"
    cockpit = AGENTS / "src/benethos_mailbox_agents/cockpit"
    sheet = "static/css/app.css"
    assert (cockpit / sheet).read_bytes() == (service / sheet).read_bytes()


JINJA = re.compile(r"\{%.*?%\}|\{#.*?#\}", re.S)


@pytest.mark.parametrize(
    "folder",
    [
        SERVICE / "src/benethos_mailbox_service/web/pages/templates",
        AGENTS / "src/benethos_mailbox_agents/cockpit/templates",
    ],
    ids=["service", "cockpit"],
)
def test_no_template_carries_what_the_policy_drops(folder: Path) -> None:
    templates = list(folder.rglob("*.html"))
    assert len(templates) > 5
    found = [
        f"{template.name}: {said[0]}"
        for template in templates
        # Not what a template sets for itself, such as ``once = ...``.
        if (said := INLINE.search(JINJA.sub("", template.read_text("utf-8"))))
    ]
    assert found == []


@pytest.mark.parametrize(
    "part",
    [
        '<p style="width: 1rem">',
        "<style>a { }</style>",
        "<script>go()</script>",
        "<form\nonsubmit='go()'>",
        '<a href="javascript:go()">',
    ],
)
def test_the_rule_sees_what_the_policy_drops(part: str) -> None:
    assert INLINE.search(part)
    assert not INLINE.search('<script src="/ui/static/js/app.js" defer></script>')


def test_the_sign_in_of_the_cockpit_counts_like_the_services() -> None:
    """The cockpit keeps its sessions and counts failed sign-ins with the
    numbers of the pages of the service."""
    cockpit = importlib.import_module("benethos_mailbox_agents.cockpit.security")
    throttle = importlib.import_module("benethos_mailbox_service.domain.auth.throttle")
    session = importlib.import_module("benethos_mailbox_service.web.pages.session")
    assert (cockpit.IDLE, cockpit.MAX_AGE) == (session.IDLE, session.MAX_AGE)
    names = ("LIMIT", "WINDOW", "LOCKOUT", "MAX_SOURCES")
    assert [getattr(cockpit, name) for name in names] == [
        getattr(throttle, name) for name in names
    ]


def test_the_cockpit_links_to_a_page_the_service_serves() -> None:
    """The page of a message in the cockpit links to the mail in the UI of
    the service. A renamed page of the service turns this red, not a link
    dead."""
    cockpit = importlib.import_module("benethos_mailbox_agents.cockpit.app")
    session = importlib.import_module("benethos_mailbox_service.web.pages.session")
    mail = importlib.import_module("benethos_mailbox_service.web.pages.routes.mail")
    served = {
        session.PATH + route.path
        for route in mail.router.routes
        if "GET" in getattr(route, "methods", ())
    }
    assert cockpit.SERVICE_MAIL in served
