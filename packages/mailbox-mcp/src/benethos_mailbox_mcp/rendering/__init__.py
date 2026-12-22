"""What the model sees, by subject, each module a namespace: ``mail``,
marked as foreign by ``marker``, ``outbox``, ``answers`` (what a tool answers as
JSON), ``pdf`` (pages as PNG) and ``images`` (their size)."""

from __future__ import annotations

from . import answers, images, mail, marker, outbox, pdf

__all__ = [
    "answers",
    "images",
    "mail",
    "marker",
    "outbox",
    "pdf",
]
