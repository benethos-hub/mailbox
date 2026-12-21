"""The start of the oauth program: the start of pass-through, with the
token of a connected app made for this server's public address, and the
document of the protected resource that tells a client where to sign
in."""

from __future__ import annotations

import logging

from ...callers import Protected, Way
from .. import passthrough
from .settings import OAuthSettings

# The source the log has always named, from before the programs.
logger = logging.getLogger("benethos_mailbox_mcp.cli")


def serve(settings: OAuthSettings) -> None:
    """Starts the server whose callers each come with the token of a
    connected app, or a catalogue, which heeds neither of its two
    addresses, or stops with the reason it may not serve as set."""
    if settings.catalogue:
        passthrough.served(settings, passthrough.catalogue(settings))
        return
    if settings.public_url is None or settings.authorization_server is None:
        raise RuntimeError("both addresses are needed outside a catalogue")
    environment = passthrough.service(settings)
    way = Way(settings.public_url)
    built = passthrough.with_callers(settings, environment, way)
    logger.info(
        "serving over %s for mailbox-service at %s in the way oauth, as "
        "%s, each caller with the token of a connected app from %s",
        settings.transport,
        environment.url,
        way.resource,
        settings.authorization_server,
    )
    protected = Protected(settings.public_url, settings.authorization_server)
    passthrough.served(settings, built, protected)
