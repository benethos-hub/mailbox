"""The settings that apply, the same for both clients."""

from __future__ import annotations

from collections.abc import Callable

from .api_fake import FakeApi

ANSWER = {
    "groups": [
        {
            "name": "retention",
            "title": "Retention",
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
                    "minimum": 0,
                    "exclusive_minimum": None,
                    "maximum": None,
                    "choices": None,
                }
            ],
        },
        {
            "name": "identities",
            "title": "Sign-in with Microsoft and Google",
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
                }
            ],
        },
        {
            "name": "connect",
            "title": "Connected apps",
            "settings": [
                {
                    "name": "connect_redirect_hosts",
                    "variable": "MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS",
                    "label": "Hosts a sign-in may go back to",
                    "help": "Over https.",
                    "type": "list",
                    "value": ["claude.ai", "chatgpt.com"],
                    "set": True,
                    "origin": "default",
                    "choices": None,
                }
            ],
        },
    ]
}


async def test_get_settings(make_client: Callable) -> None:
    api = FakeApi(ANSWER)
    found = await make_client(api).get_settings()
    assert api.call() == ("GET", "/v1/settings", {}, None)
    retention, identities, connect = found.groups
    [audit] = retention.settings
    assert (audit.value, audit.origin, audit.minimum) == (30, "outside", 0.0)
    [secret] = identities.settings
    assert (secret.type, secret.value, secret.set) == ("secret", None, False)
    [hosts] = connect.settings
    assert hosts.value == ("claude.ai", "chatgpt.com")
