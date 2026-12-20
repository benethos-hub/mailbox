"""The table of settings in the service's README names every setting."""

from __future__ import annotations

import re

from benethos_mailbox_service.config import Settings

from .source_helpers import REPOSITORY


def test_the_readme_names_every_setting() -> None:
    """Each field of Settings stands in the table of the README's
    section Settings as MAILBOX_SERVICE_<NAME>, and the table names no
    setting the service does not read."""
    text = (REPOSITORY / "packages" / "mailbox-service" / "README.md").read_text(
        encoding="utf-8"
    )
    table = text.split("\n## Settings\n", 1)[1].split("\n## ", 1)[0]
    named = {n.lower() for n in re.findall(r"`MAILBOX_SERVICE_([A-Z0-9_]+)`", table)}
    assert set(Settings.model_fields) - named == set()
    assert named - set(Settings.model_fields) == set()
