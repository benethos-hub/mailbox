"""The headers every answer under ``/ui`` carries: the content security
policy and what keeps a page out of frames and caches."""

from __future__ import annotations

from collections.abc import Callable

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .session import PATH


def security_headers(sign_in_hosts: list[str]) -> list[tuple[bytes, bytes]]:
    """No inline script or style, no framing, nothing loaded from elsewhere.
    Forms post here only. The one exception is the redirect of an OAuth
    sign-in to its provider's ``sign_in_hosts``."""
    form_action = " ".join(["'self'", *(f"https://{h}" for h in sign_in_hosts)])
    policy = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; frame-ancestors 'none'; "
        f"form-action {form_action}; base-uri 'none'"
    )
    return [
        (b"content-security-policy", policy.encode("ascii")),
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"same-origin"),
        (b"cache-control", b"no-store"),
    ]


class Security:
    """Security headers on every answer under ``/ui``. A header the answer
    sets itself, such as the policy of the documentation page, stays as
    the answer set it. ``sign_in_hosts`` is asked when an answer starts:
    the apps of the providers change while the service runs. ``static``
    are the prefixes of files that are the same for every user."""

    def __init__(
        self,
        app: ASGIApp,
        sign_in_hosts: Callable[[], list[str]],
        static: tuple[str, ...],
    ) -> None:
        self.app = app
        self.sign_in_hosts = sign_in_hosts
        self.static = static

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PATH):
            await self.app(scope, receive, send)
            return

        static = scope["path"].startswith(self.static)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = security_headers(self.sign_in_hosts())
                if static:
                    # The same for every user: kept, and asked again before
                    # use, which the file's ETag answers with 304.
                    headers = [
                        (name, b"no-cache" if name == b"cache-control" else value)
                        for name, value in headers
                    ]
                own = list(message.get("headers", []))
                named = {name.lower() for name, _ in own}
                added = [(n, v) for n, v in headers if n not in named]
                message["headers"] = [*own, *added]
            await send(message)

        await self.app(scope, receive, send_with_headers)
