"""Folders of revisions for the tests of the revisions: a first that
makes ``meta`` and a table of five items, and a second of a body the
test gives."""

from __future__ import annotations

import textwrap
from pathlib import Path

# The first revision of each folder: meta, and a table of five items.
FIRST = """
    import sqlalchemy as sa
    from alembic import op
    from benethos_mailbox_service.data.storage.sql.revisions import Revision

    class R0026Items(Revision):
        version = 26

        def steps(self):
            op.create_table("meta", sa.Column("key", sa.Text, primary_key=True),
                            sa.Column("value", sa.Text))
            items = op.create_table("items",
                                    sa.Column("id", sa.Text, primary_key=True),
                                    sa.Column("name", sa.Text),
                                    sa.Column("folded", sa.Text))
            op.bulk_insert(items, [{"id": f"i{n}", "name": f"Name {n}"}
                                   for n in range(5)])

    revision, down_revision, upgrade = R0026Items.alembic()
"""

# The second: its class body after the line ``version = {version}``.
SECOND = """
    import sqlalchemy as sa
    from alembic import op
    from benethos_mailbox_service.data.storage.sql.revisions import Revision

    ITEMS = sa.table("items", sa.column("id"), sa.column("name"))

    class R{version:04d}Step(Revision):
        version = {version}
{body}

    revision, down_revision, upgrade = R{version:04d}Step.alembic()
"""


def second(body: str, version: int = 27) -> str:
    """The second revision with ``body`` as its class body, of
    ``version``, 27 after the first of a folder."""
    inner = textwrap.indent(textwrap.dedent(body).strip("\n"), " " * 8)
    return textwrap.dedent(SECOND.format(body=inner, version=version))


def steps_in(folder: Path, body: str) -> Path:
    """``folder`` with the first revision and a second of ``body``."""
    folder.mkdir(exist_ok=True)
    (folder / "r0026_items.py").write_text(textwrap.dedent(FIRST), encoding="utf-8")
    (folder / "r0027_step.py").write_text(second(body), encoding="utf-8")
    return folder
