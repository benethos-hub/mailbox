"""A number a service reads when it uses it. A setting that changes while
the service runs reaches its consumer as a function without arguments,
which the assembly binds to the settings that apply
(docs/mailbox-service/concept/settings.md 7.10). A fixed value, such as
a default or a number in a test, is given as itself."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeAlias, TypeVar

T = TypeVar("T")

# A value, or a function that answers the value that applies now.
Settable: TypeAlias = T | Callable[[], T]


def value_now(setting: Settable[T]) -> T:
    """The value that applies now."""
    if callable(setting):
        return setting()
    return setting
