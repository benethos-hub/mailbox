"""HTTP, the one home of ``httpx``.

``safe`` fetches from hosts built from what a user typed, guarded against
request forgery. ``api`` talks JSON to the known hosts of a provider, such
as an OAuth token endpoint. ``post`` posts events to webhook receivers.
``server`` talks JSON to a mail server an account names, such as a JMAP
server. ``beside`` talks JSON to a service beside this one, at an address
of the settings.
"""

from __future__ import annotations

from .api import (
    Answer,
    ApiClient,
    Params,
    path_part,
    refuse_dot_segments,
    refused,
    standard_refusals,
)
from .beside import BesideClient, plain_http_refused
from .post import WebhookPoster, is_receiver_address
from .safe import (
    Answered,
    HostCheck,
    Lookup,
    Resolve,
    SafeFetcher,
    host_addresses,
    host_addresses_now,
    is_public_address,
)
from .server import ServerClient

__all__ = [
    "Answer",
    "Answered",
    "ApiClient",
    "BesideClient",
    "HostCheck",
    "Params",
    "Lookup",
    "Resolve",
    "SafeFetcher",
    "ServerClient",
    "WebhookPoster",
    "host_addresses",
    "host_addresses_now",
    "refuse_dot_segments",
    "is_receiver_address",
    "is_public_address",
    "path_part",
    "plain_http_refused",
    "refused",
    "standard_refusals",
]
