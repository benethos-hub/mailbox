"""The refusals of a file to attach, as the model reads them, and the
size the service takes."""

from __future__ import annotations

from benethos_mailbox_common.values import sizes

from ..errors import ToolError

# What the service takes for the new files of one mail together.
# tests/test_api_names.py holds it to the service's number.
MAX_BYTES = 25 * sizes.MIB

_NOTHING = "Nothing was saved or sent."
# The folders or addresses a refusal names at most, the rest counted.
SHOWN = 5


def within(size: int, filename: str, left: int) -> None:
    """Refuses an empty file, and one larger than ``left``."""
    if size == 0:
        raise refused(filename, "the file is empty.", "an empty file")
    if size > left:
        raise too_large(filename, size, left)


def too_large(filename: str, size: int, left: int) -> ToolError:
    """``filename`` holds ``size`` bytes, where ``left`` are left."""
    return refused(
        filename,
        f"{_amount(size)} is more than the {_amount(max(left, 0))} left of the"
        f" {MAX_BYTES // sizes.MIB} MiB the files of one mail take together.",
        "a file too large",
    )


def _amount(size: int) -> str:
    """``size`` in MiB, below a tenth of one in bytes."""
    return f"{size / sizes.MIB:.1f} MiB" if size >= sizes.MIB // 10 else f"{size} bytes"


def listed(allowed: tuple[object, ...]) -> str:
    """The first ``SHOWN`` of ``allowed``, the rest counted."""
    shown = ", ".join(str(each) for each in allowed[:SHOWN])
    more = len(allowed) - SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def refused(filename: str, said: str, kind: str) -> ToolError:
    """The refusal of the file ``filename``, as the model reads it, and
    ``kind`` for the log."""
    return ToolError(f"{filename}: {said} {_NOTHING}", kind)
