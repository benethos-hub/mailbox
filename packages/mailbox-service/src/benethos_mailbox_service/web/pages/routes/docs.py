"""The API documentation at ``/ui/docs``: Swagger UI over the OpenAPI
document, from a copy of its own in ``web/pages/docs/``, for whoever is
signed in.

The page, the document it shows and the files it loads all ask for a
session. Without one the UI sends the visitor to its sign-in and back.
The page asks no other host, so nothing of a visitor reaches a third
party and nothing from elsewhere runs in it. It starts Swagger UI from a
script file, never inline, and its content security policy allows script
from the service alone. The framework's own pages and its open
``/openapi.json`` are switched off in the assembly.
"""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ..deps import Viewer
from ..session import PATH as UI

router = APIRouter()

PAGE = "/docs"
DOCUMENT = "/openapi.json"
FILES = f"{PAGE}/static"
FILES_DIR = Path(__file__).parents[1] / "docs"
# The service's own icon, as the pages of the UI name it.
ICON = f"{UI}/static/img/icon.svg"

POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; "
    "base-uri 'none'"
)
HEADERS = {"Content-Security-Policy": POLICY, "Referrer-Policy": "same-origin"}

# Serves a file of the folder by its path, and refuses one outside it.
_files = StaticFiles(directory=FILES_DIR)


@router.get(PAGE)
async def docs_page(request: Request, caller: Viewer) -> HTMLResponse:
    """Swagger UI under a slim bar of our own: the way back to the UI and
    where to make the token the calls need."""
    title = html.escape(request.app.title)
    tokens = html.escape(f"{UI}/users/{caller.user_id}?tab=access")
    home = f'<img src="{ICON}" alt="" width="20" height="20"> {title}'
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} - Swagger UI</title>
<link rel="stylesheet" href="{UI}{FILES}/vendor/swagger-ui/swagger-ui.css">
<link rel="stylesheet" href="{UI}{FILES}/docs.css">
<link rel="icon" href="{ICON}" type="image/svg+xml">
</head>
<body>
<header class="docs-bar">
<a class="docs-home" href="{UI}">{home}</a>
<span>Calls need a token. <a href="{tokens}">Make one on your page</a>.</span>
</header>
<div id="swagger-ui" data-openapi="{UI}{DOCUMENT}"></div>
<script src="{UI}{FILES}/vendor/swagger-ui/swagger-ui-bundle.js"></script>
<script src="{UI}{FILES}/docs.js"></script>
</body>
</html>
"""
    return HTMLResponse(page, headers=HEADERS)


@router.get(DOCUMENT)
async def docs_document(request: Request, _: Viewer) -> JSONResponse:
    return JSONResponse(request.app.openapi())


@router.get(FILES + "/{path:path}")
async def docs_file(request: Request, path: str, _: Viewer) -> Response:
    return await _files.get_response(path, request.scope)
