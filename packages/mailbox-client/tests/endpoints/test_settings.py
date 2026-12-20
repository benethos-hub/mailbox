"""The settings that apply, the same for both clients."""

from __future__ import annotations

from collections.abc import Callable

from .api_fake import FakeApi

ANSWER = {
    "groups": [
        {
            "name": "retention",
            "title": "Retention",
            "description": "How long the service keeps its records.",
            "settings": [
                {
                    "name": "audit_days",
                    "variable": "MAILBOX_SERVICE_AUDIT_DAYS",
                    "label": "Days an audit record is kept",
                    "help": "0 keeps every record.",
                    "type": "integer",
                    "value": 30,
                    "set": True,
                    "origin": "outside",
                    "changeable": False,
                    "at_start": False,
                    "minimum": 0,
                    "exclusive_minimum": None,
                    "maximum": None,
                    "choices": None,
                }
            ],
        },
        {
            "name": "accounts",
            "title": "Connecting accounts",
            "description": "Which kinds of account can be connected.",
            "settings": [
                {
                    "name": "oauth_google_client_secret",
                    "variable": "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET",
                    "label": "Google: client secret",
                    "help": "Of that client.",
                    "type": "secret",
                    "value": None,
                    "set": False,
                    "origin": "default",
                    "changeable": False,
                    "at_start": False,
                }
            ],
        },
        {
            "name": "connect",
            "title": "Connected apps",
            "description": "Which apps may sign in for a user.",
            "settings": [
                {
                    "name": "connect_redirect_hosts",
                    "variable": "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS",
                    "label": "Hosts a sign-in may go back to",
                    "help": "Over https.",
                    "type": "list",
                    "value": ["claude.ai", "chatgpt.com"],
                    "set": True,
                    "origin": "changed",
                    "changeable": True,
                    "at_start": False,
                    "choices": None,
                    "configured": ["claude.ai"],
                },
                {
                    "name": "connect_resources",
                    "variable": "MAILBOX_SERVICE_CONNECT_RESOURCES",
                    "label": "MCP instances",
                    "help": "Over https.",
                    "type": "list",
                    "value": ["https://mcp.example.org/mcp"],
                    "set": True,
                    "origin": "default",
                    "changeable": True,
                    "at_start": False,
                    "fixed": ["https://mcp.example.org/mcp"],
                },
            ],
        },
    ],
    "source": "database",
}


async def test_get_settings(make_client: Callable) -> None:
    api = FakeApi(ANSWER)
    found = await make_client(api).get_settings()
    assert api.call() == ("GET", "/v1/settings", {}, None)
    retention, accounts, connect = found.groups
    [audit] = retention.settings
    assert (audit.value, audit.origin, audit.minimum) == (30, "outside", 0.0)
    [secret] = accounts.settings
    assert (secret.type, secret.value, secret.set) == ("secret", None, False)
    assert found.source == "database"
    assert retention.description == "How long the service keeps its records."
    assert (audit.changeable, audit.at_start, audit.configured) == (False, False, None)
    hosts, resources = connect.settings
    assert hosts.value == ("claude.ai", "chatgpt.com")
    assert (hosts.origin, hosts.changeable, hosts.configured) == (
        "changed",
        True,
        ("claude.ai",),
    )
    assert (hosts.fixed, resources.fixed) == (None, ("https://mcp.example.org/mcp",))
