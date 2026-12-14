"""Whether the service answers: ``/health``, outside ``/v1`` and open
without a token, where the client sends its token all the same, and
``/v1/health``, which names the version to any token."""

from __future__ import annotations

from ..calls import Call, path
from ..models import Health, ServiceHealth


def health() -> Call[Health]:
    return Call(
        "GET",
        "/health",
        lambda found: Health(
            status=str(found["status"]), version=str(found["version"])
        ),
    )


def get_health() -> Call[ServiceHealth]:
    return Call(
        "GET",
        path("health"),
        lambda found: ServiceHealth(
            status=str(found["status"]), version=str(found["version"])
        ),
    )
