"""What may serve over HTTP: one rule for the start of every program and
for ``serve_http``."""

from __future__ import annotations

import pytest
from mcp.server.transport_security import TransportSecurityMiddleware

from benethos_mailbox_mcp.serving import guards
from benethos_mailbox_mcp.settings import Base


@pytest.mark.parametrize("per_caller", [True, False])
@pytest.mark.parametrize("token", [None, "bearer"])
@pytest.mark.parametrize("catalogue", [True, False])
@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "0.0.0.0"])
@pytest.mark.parametrize("hosts", [[], ["mcp.example.org"]])
@pytest.mark.parametrize(
    "origins", [[], ["*://mcp.example.org"], ["https://mcp.example.org"]]
)
def test_the_one_rule_of_what_may_serve(
    host: str,
    hosts: list[str],
    origins: list[str],
    catalogue: bool,
    token: str | None,
    per_caller: bool,
) -> None:
    """Origins without a host first, on every bind and of a catalogue
    too, then the open bind, which needs its guard and its hosts."""
    settings = Base(
        host=host, allowed_hosts=hosts, allowed_origins=origins, catalogue=catalogue
    )
    said = guards.refusal(settings, token, per_caller=per_caller)
    if origins == ["*://mcp.example.org"] and not hosts:
        assert said is not None and "names no http or https origin" in said
    elif catalogue or host != "0.0.0.0" or (per_caller or token) and (hosts or origins):
        assert said is None
    else:
        assert said is not None and said.startswith("over HTTP on 0.0.0.0 it needs")
        assert ("MAILBOX_MCP_BEARER_TOKEN" in said) is not per_caller


@pytest.mark.parametrize("name", ["127.0.0.1", "localhost", "[::1]"])
@pytest.mark.parametrize("port", ["", ":80", ":8000"])
def test_this_machine_is_named_with_and_without_a_port(name: str, port: str) -> None:
    """A client leaves out port 80, which is that of http."""
    settings = guards.transport_security("127.0.0.1", [], [])
    checks = TransportSecurityMiddleware(settings)
    assert checks._validate_host(name + port)
    assert checks._validate_origin(f"http://{name}{port}")
    assert not checks._validate_host(f"{name}.example{port}")
