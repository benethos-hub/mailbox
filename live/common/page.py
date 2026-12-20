"""What a live check reads from a page the service renders. Patterns,
not a parser: each one is held to the page it reads by
``tests/test_live_ui_links.py``, so a change of a page shows offline and
not at the next live run.
"""

from __future__ import annotations

import re

# The form of a user id the service gives.
USER_ID = r"usr_[0-9a-f]+"


def user_link(page: str, ids: str = USER_ID) -> re.Match[str] | None:
    """The first link of a page to a user's page. Group ``path`` is the
    page, group ``id`` the user's id. A link may carry a query, which
    neither group holds."""
    return re.search(rf'href="(?P<path>/ui/users/(?P<id>{ids}))["?]', page)
