"""A list of records newest first, page by page: the rows of a table
before a cursor, by a time and the id. The comparison with the cursor
and the order of the rows are written once, so they agree."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import sqlalchemy as sa

from ....common.clock import iso
from ...models import Before

if TYPE_CHECKING:
    from .database import Database


def newest_first(  # noqa: PLR0913
    db: Database,
    table: sa.Table,
    at: sa.Column[str],
    where: Sequence[sa.ColumnElement[bool]],
    *,
    limit: int,
    before: Before | None,
) -> list[sa.RowMapping]:
    """The first ``limit`` rows of ``table`` that match ``where``, newest
    first by ``at`` and then the id, after ``before`` when it is given."""
    found = list(where)
    if before is not None:
        found.append(sa.tuple_(at, table.c.id) < sa.tuple_(iso(before.at), before.id))
    with db.connected() as conn:
        rows = conn.execute(
            sa.select(table)
            .where(*found)
            .order_by(at.desc(), table.c.id.desc())
            .limit(limit)
        ).mappings()
        return list(rows)
