"""The pages of the UI as a reader reaches them: from the overview on, link
by link, each asked once with a GET."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from fastapi.testclient import TestClient

# What leads away from the pages, or is no page.
_NO_PAGE = re.compile(r"^(https?:|#|/ui/static|/ui/docs)")
# Pages at most: a list that links to itself with one more filter each
# time would never end.
MOST = 200


@dataclass
class Walk:
    """``pages``: each page by its address. ``dead``: each link that
    answers an error, with the page that shows it, and the status."""

    pages: dict[str, str] = field(default_factory=dict)
    dead: dict[str, int] = field(default_factory=dict)


def _links(page: str) -> set[str]:
    hrefs = re.findall(r'<a [^>]*href="([^"]+)"', page)
    found = {html.unescape(href) for href in hrefs}
    return {link.split("#")[0] for link in found if not _NO_PAGE.match(link)}


def walked_from(client: TestClient, *starts: str) -> Walk:
    """The pages reached from ``starts``."""
    walk = Walk()
    seen = set(starts)
    queue = [(start, "the start") for start in starts]
    while queue and len(seen) < MOST:
        path, shown_on = queue.pop(0)
        answer = client.get(path)
        if answer.status_code >= 400:
            walk.dead[f"{shown_on} -> {path}"] = answer.status_code
            continue
        if "text/html" not in answer.headers["content-type"]:
            continue
        walk.pages[path] = answer.text
        for link in sorted(_links(answer.text) - seen):
            seen.add(link)
            queue.append((link, path))
    return walk
