"""What the model sees, by subject, each module a namespace: ``mail``,
marked as foreign, ``outbox``, ``answers`` (what a tool answers as
JSON), ``pdf`` (pages as PNG) and ``images`` (their size)."""

from __future__ import annotations

from . import answers, images, mail, outbox, pdf

__all__ = [
    "answers",
    "images",
    "mail",
    "outbox",
    "pdf",
]
