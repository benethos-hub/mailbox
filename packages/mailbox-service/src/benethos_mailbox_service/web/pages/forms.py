"""What a submitted form can be wrong about, said in one way."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, TypeVar

from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from starlette.datastructures import FormData

from benethos_mailbox_common.log import redact

from ...errors import MailboxServiceError
from .refusals import in_page_words
from .session import Left

# A refused form comes back with this status, what was typed, the reason.
REFUSED = 400


class FormError(ValueError):
    """What the form holds is not what the domain takes yet. ``message``
    reads like a domain error's, so a page shows either the same way.
    ``field`` names the field it belongs to, when the form knows it."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field

    @property
    def message(self) -> str:
        return str(self)


# A whole number as a form takes it: the digits 0 to 9, no more than eighteen.
_WHOLE = re.compile(r"[0-9]{1,18}")


def whole_number(text: str) -> int | None:
    """``text`` as a whole number, or ``None`` when it is not one.
    ``str.isdigit`` also takes a digit such as ``²``, which ``int``
    refuses, and ``int`` refuses a number of thousands of digits too."""
    return int(text) if _WHOLE.fullmatch(text) else None


# What a model refuses, by the kind of problem, in the pages' words. Any
# other kind is a rule of our own models, whose text is ours already.
_PROBLEMS = {
    "missing": "fill it in",
    "too_short": "choose at least {min_length}",
    "too_long": "choose at most {max_length}",
    "string_too_short": "fill it in",
    "string_too_long": "write at most {max_length} characters",
    "string_pattern_mismatch": "it holds a character that is not allowed",
    "literal_error": "choose one of the choices",
    "enum": "choose one of the choices",
    "int_parsing": "write a whole number",
    "float_parsing": "write a number",
    "datetime_parsing": "write a date and a time",
    "date_from_datetime_parsing": "write a date",
}


def first_problem(exc: ValidationError, labels: Mapping[str, str] | None = None) -> str:
    """The first thing a model refused, as ``Field: reason``, the field
    by its label in ``labels`` or else by its name, and the reason in the
    pages' words."""
    problem = exc.errors()[0]
    said = _PROBLEMS.get(problem["type"])
    if said is None:
        reason = str(problem["msg"]).removeprefix("Value error, ")
    else:
        reason = said.format_map(
            {"min_length": "", "max_length": ""} | dict(problem.get("ctx") or {})
        ).replace("at least 1", "at least one")
    loc = [part for part in problem["loc"] if isinstance(part, str)]
    where = (
        (labels or {}).get(loc[0], loc[0].replace("_", " ").capitalize()) if loc else ""
    )
    return f"{where}: {reason}" if where else reason


def text_of(form: Mapping[str, object], key: str, *, strip: bool = True) -> str:
    """A field of a submitted form as text, empty when it is not there,
    without the spaces around it unless ``strip`` is false."""
    value = form.get(key)
    if not isinstance(value, str):
        return ""  # not there, or a file sent under the field's name
    return value.strip() if strip else value


def texts_of(form: FormData, key: str) -> list[str]:
    """Every value of a field that a form sends several times, such as
    ticked boxes, as text. Empty values and files are left out."""
    return [v for v in form.getlist(key) if isinstance(v, str) and v]


def entries_of(form: FormData, key: str) -> list[str]:
    """Every entry of a list as the form sends it, the empty field of a
    new one among them, without a file sent under the field's name."""
    return [v for v in form.getlist(key) if isinstance(v, str)]


def _field_of(exc: ValidationError) -> str | None:
    """The field the first problem of a model lies in."""
    loc = exc.errors()[0]["loc"]
    return loc[0] if loc and isinstance(loc[0], str) else None


M = TypeVar("M", bound=BaseModel)


def model_of(
    model: type[M],
    fields: Mapping[str, Any],
    *,
    error: type[FormError] = FormError,
    message: str | None = None,
) -> M:
    """``model`` from what a form holds. What it refuses raises ``error``,
    with ``message`` or else the first problem."""
    try:
        return model.model_validate(fields)
    except ValidationError as exc:
        said = message or first_problem(exc)
        raise error(said, field=_field_of(exc)) from None


# The page of a form again, with what was typed and the reason it was
# refused.
Again = Callable[[str], Response | Awaitable[Response]]


class FormFailedError(Exception):
    """A form did not go through. With ``again`` its page is shown again
    with what was typed and the error, else the browser goes back to
    ``path``. Either page shows what the form ``left``: the error, the
    dialog to open again, the field to mark. The pages' error handler
    does either."""

    def __init__(self, path: str, left: Left, again: Again | None = None) -> None:
        super().__init__(left.error)
        self.path = path
        self.left = left
        self.again = again

    @property
    def error(self) -> str:
        return self.left.error or ""


@contextmanager
def failing(
    path: str,
    prefix: str = "",
    again: Again | None = None,
    dialog: str | None = None,
    first: str | None = None,
    field: str | None = None,
    typed: Mapping[str, str] | None = None,
) -> Iterator[None]:
    """A domain error or a form error inside sends the browser back to
    ``path`` with the message, ``prefix`` in front of it, or shows the
    form's page ``again``: an editor keeps what was typed (docs/mailbox-service/UI.md
    4.7). A form sent from a dialog names it as ``dialog``: the page opens it
    again with the message. A form with a second factor names the
    method it came by as ``first`` (``first_way``): the page shows it
    first again. The page marks the field the error names, else the one
    named as ``field``. ``typed``: what a page that is not shown ``again``
    puts back into its fields, by their names. A secret is never passed
    here."""
    try:
        yield
    except (MailboxServiceError, FormError) as exc:
        # The API names the field in front, a page shows where it stands.
        said = exc.message
        if exc.field is not None:
            said = said.removeprefix(f"{exc.field}: ")
        left = Left(
            error=redact.redact(f"{prefix}{in_page_words(said)}"),
            dialog=dialog,
            first=first,
            field=exc.field or field,
            typed=dict(typed or {}),
        )
        raise FormFailedError(path, left, again) from None
