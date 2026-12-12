"""The templates of the cockpit: the Jinja2 environment, its filters and
``render``. The only module of the cockpit that imports ``jinja2``.

Everything a page shows is escaped as HTML, and no template marks a text
as safe. Formatting happens in the filters here, never in a template.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any

import jinja2
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from benethos_mailbox_common.times import shown

from .. import __version__
from .words import decided_by, done_as, planned_as, step_named

__all__ = ["STATIC_DIR", "TEMPLATE_DIR", "render"]

HERE = Path(__file__).resolve().parent
TEMPLATE_DIR = HERE / "templates"
STATIC_DIR = HERE / "static"
MISSING = "—"
# An id longer than LONG shows as its first HEAD and last TAIL characters
# where it is the text of a link or a line, the whole id in its title.
LONG, HEAD, TAIL = 20, 8, 6
# The characters of a subject in the title of a page and its crumbs.
SUBJECT_SHOWN = 60

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
# A typo in a template raises instead of rendering an empty cell.
templates.env.undefined = jinja2.StrictUndefined


@jinja2.pass_context
def when(context: Any, value: datetime | None) -> str:
    """A time to the minute in the cockpit's time zone, ``zone`` of the
    page, with the zone's short name, such as CET, or UTC."""
    return _local(context, value, shown.to_minute)


@jinja2.pass_context
def day(context: Any, value: datetime | None) -> str:
    """The day of a time in the cockpit's time zone, the first of the two
    lines of :func:`when` in a narrow cell."""
    return _local(context, value, shown.to_day)


@jinja2.pass_context
def clock(context: Any, value: datetime | None) -> str:
    """The time of day in the cockpit's time zone with the zone's short
    name, the second of the two lines of :func:`when`."""
    return _local(context, value, shown.to_clock)


def _local(
    context: Any, value: datetime | None, form: Callable[[datetime, tzinfo], str]
) -> str:
    if value is None:
        return MISSING
    return form(value, context.get("zone") or UTC)


def short_id(value: str) -> str:
    """``value`` shortened when it is longer than :data:`LONG`."""
    if len(value) <= LONG:
        return value
    return f"{value[:HEAD]}…{value[-TAIL:]}"


def short_subject(value: str) -> str:
    """A subject cut to :data:`SUBJECT_SHOWN` characters."""
    if len(value) <= SUBJECT_SHOWN:
        return value
    return value[: SUBJECT_SHOWN - 1].rstrip() + "…"


@jinja2.pass_context
def fact_value(context: Any, value: Any) -> Any:
    """A fact as a page shows it: a time as :func:`when` does."""
    if isinstance(value, datetime):
        return when(context, value)
    return or_missing(value)


def or_missing(value: Any) -> Any:
    return MISSING if value is None or value == "" else value


def found(value: bool | None) -> str:
    """Whether a quote was found in the mail, as the page of a message says
    it."""
    if value is None:
        return "not checked"
    return "found" if value else "not found"


templates.env.filters.update(
    when=when,
    day=day,
    clock=clock,
    or_missing=or_missing,
    fact_value=fact_value,
    found=found,
    decided_by=decided_by,
    done_as=done_as,
    planned_as=planned_as,
    step_named=step_named,
    short_id=short_id,
    short_subject=short_subject,
)
templates.env.globals.update(APP_NAME="Mailbox agents", VERSION=__version__)


def render(
    request: Request, template: str, *, status_code: int = 200, **context: Any
) -> HTMLResponse:
    """``template`` with ``context``, and the app's time zone as ``zone``."""
    context.setdefault("zone", getattr(request.app.state, "zone", UTC))
    return templates.TemplateResponse(
        request, template, context, status_code=status_code
    )
