"""Where the API documentation went: ``/docs`` leads to the page of the
configuration UI at ``/ui/docs``, which asks for a sign-in, and
``/v1/openapi.json`` gives the OpenAPI document to a caller with a token.
Neither is in the document itself.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

# The page in the UI (web/pages/routes/docs.py).
PAGE = "/ui/docs"

router = APIRouter()
document_router = APIRouter()


@router.get("/docs", include_in_schema=False)
async def docs() -> RedirectResponse:
    return RedirectResponse(PAGE)


@document_router.get("/openapi.json", include_in_schema=False)
async def get_openapi(request: Request) -> JSONResponse:
    return JSONResponse(request.app.openapi())
