"""The program oauth: the document of the protected resource (RFC 9728),
which tells a client where to sign in, and the ``WWW-Authenticate`` of
a ``401`` that names it. ``serving.door.caller_door`` serves both."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from mcp.shared.auth import ProtectedResourceMetadata
from pydantic import AnyHttpUrl
from starlette.types import Scope, Send

# Where the document of a protected resource lies below a host
# (RFC 9728 3.1), and the name it gives the resource.
WELL_KNOWN = "/.well-known/oauth-protected-resource"
RESOURCE_NAME = "Mailbox"
# How long a client may keep the document, in seconds.
DOCUMENT_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class Protected:
    """The program oauth: ``resource``, the address clients reach this
    instance at, and ``authorization_server``, where they sign in."""

    resource: str
    authorization_server: str

    @property
    def metadata_url(self) -> str:
        """The address of the document, as the SDK builds it from the
        resource: ``/.well-known/oauth-protected-resource`` before its
        path."""
        found = urlsplit(self.resource)
        path = found.path if found.path != "/" else ""
        return f"{found.scheme}://{found.netloc}{WELL_KNOWN}{path}"

    @property
    def paths(self) -> frozenset[str]:
        """Every path the SDK's client asks for the document of this
        resource: the one ``metadata_url`` names, then the root's."""
        return frozenset({urlsplit(self.metadata_url).path, WELL_KNOWN})

    def document(self) -> bytes:
        """The document: the resource, its authorization server, the
        token in the header alone. It names no scope: rights are the
        user's, not narrowed per connection."""
        found = ProtectedResourceMetadata(
            resource=AnyHttpUrl(self.resource),
            authorization_servers=[AnyHttpUrl(self.authorization_server)],
            bearer_methods_supported=["header"],
            resource_name=RESOURCE_NAME,
        )
        return found.model_dump_json(exclude_none=True).encode()

    def challenge(self, presented: bool) -> bytes:
        """The ``WWW-Authenticate`` of a ``401``: the address of the
        document, and ``invalid_token`` where a token was presented
        (RFC 6750 3.1)."""
        said = f'resource_metadata="{self.metadata_url}"'
        if presented:
            said = f'error="invalid_token", {said}'
        return f"Bearer {said}".encode("ascii")


async def serve_document(scope: Scope, send: Send, protected: Protected) -> None:
    """The document of the protected resource, to anyone: it holds
    nothing secret, and a client in a browser of another origin reads
    it. ``GET`` and ``OPTIONS`` alone."""
    shared = [
        (b"access-control-allow-origin", b"*"),
        (b"access-control-allow-methods", b"GET, OPTIONS"),
    ]
    method = scope.get("method", "GET")
    if method == "OPTIONS":
        headers = [*shared, (b"access-control-max-age", b"86400")]
        await send({"type": "http.response.start", "status": 204, "headers": headers})
        await send({"type": "http.response.body", "body": b""})
        return
    if method != "GET":
        status = 405
        body = b'{"error":{"code":"method_not_allowed","message":"GET or OPTIONS"}}'
        extra = [(b"allow", b"GET, OPTIONS"), *shared]
    else:
        status = 200
        body = protected.document()
        keep = f"public, max-age={DOCUMENT_SECONDS}".encode()
        extra = [(b"cache-control", keep), *shared]
    headers = [(b"content-type", b"application/json"), *extra]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
