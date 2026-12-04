"""The documentation page ``/docs``: Swagger UI over ``/openapi.json``,
from a copy of its own in ``static/vendor/swagger-ui/``.

The page asks no other host, so nothing of a visitor reaches a third
party and nothing from elsewhere runs in it. It starts Swagger UI from a
script file, never inline, and its content security policy allows script
from the service alone. The framework's own pages are switched off in
the assembly.
"""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

PATH = "/docs"
STATIC = f"{PATH}/static"
STATIC_DIR = Path(__file__).parent / "static"
# The service's own icon, as the pages of the UI name it.
ICON = "/ui/static/img/icon.svg"

POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; "
    "base-uri 'none'"
)
HEADERS = {"Content-Security-Policy": POLICY, "Referrer-Policy": "same-origin"}

router = APIRouter()


def install(app: FastAPI) -> None:
    app.mount(STATIC, StaticFiles(directory=STATIC_DIR), name="docs-static")
    app.include_router(router)


@router.get(PATH, include_in_schema=False)
async def docs(request: Request) -> HTMLResponse:
    title = html.escape(request.app.title)
    schema = html.escape(request.app.openapi_url or "", quote=True)
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} - Swagger UI</title>
<link rel="stylesheet" href="{STATIC}/vendor/swagger-ui/swagger-ui.css">
<link rel="icon" href="{ICON}" type="image/svg+xml">
</head>
<body>
<div id="swagger-ui" data-openapi="{schema}"></div>
<script src="{STATIC}/vendor/swagger-ui/swagger-ui-bundle.js"></script>
<script src="{STATIC}/docs.js"></script>
</body>
</html>
"""
    return HTMLResponse(page, headers=HEADERS)
