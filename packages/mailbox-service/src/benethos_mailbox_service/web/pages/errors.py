"""Errors in the configuration UI: a page, not JSON."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from .refusals import error_words
from .templates import render


def error_page(
    request: Request, status: int, message: str, title: str | None = None
) -> HTMLResponse:
    """A page that cannot be shown: a sentence in the page's words, and
    the domain's text small under it where the sentence is not that
    text (UI 4.7)."""
    words = error_words(status, message, request.method in ("GET", "HEAD"))
    return render(
        request,
        "pages/error.html",
        page="error",
        status_code=status,
        title=title or words.title,
        message=words.sentence,
        detail=words.detail,
    )
