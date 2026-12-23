"""What a request of each route needs so that no empty field refuses it:
the bodies of the API's operations and the forms of the pages."""

from __future__ import annotations

from typing import Any

HOOK = {"url": "https://hooks.example.org/mail"}
GRANT = {"accounts": ["*"], "allow": ["mail.read"]}

# A body the document takes, for each operation that has one, so nothing
# but the right can refuse it.
BODIES: dict[str, Any] = {
    "batch_messages": {"ids": ["m1"], "action": "delete"},
    "create_account": {"provider": "memory", "email": "new@example.org"},
    "create_draft": {"subject": "A draft"},
    "create_folder": {"name": "Projects"},
    "create_role": {"id": "made", "grants": [GRANT]},
    "create_token": {"name": "made"},
    "create_user": {"name": "made"},
    "create_webhook": HOOK,
    "discover_account": {"email": "someone@example.org"},
    "get_message_summaries": {"ids": ["m1"]},
    "replace_role": {"grants": [GRANT]},
    "send_draft": {},
    "send_message": {"to": [{"email": "boss@example.org"}], "text": "Hello"},
    "set_password": {"password": "a long passphrase for this"},
    "share_attachment": {},
    "start_device_oauth": {},
    "update_account": {"display_name": "Renamed"},
    "update_draft": {"subject": "Changed"},
    "update_folder": {"name": "Renamed"},
    "update_message": {"seen": True},
    "update_user": {"description": "Changed"},
    "update_webhook": {"url": "https://elsewhere.example.org/"},
}

# What a query must name.
QUERIES = {"list_threads": {"folder": "inbox"}}

# A form whose empty fields the route refuses before it asks for the
# right. Filled, the refusal can come only from the right. A value in
# braces is the id of a record of the walk.
_HOOK_FORM = {**HOOK, "events": "message.created", "every": "1"}
FILLED: dict[str, dict[str, str | list[str]]] = {
    "/ui/accounts": {
        "email": "added@example.org",
        "display_name": "Added",
        "provider": "memory",
    },
    "/ui/accounts/{account_id}/mail/{message_id}/keywords": {"add": "project-x"},
    "/ui/accounts/{account_id}/mail/{message_id}/move": {"folder": "archive"},
    "/ui/accounts/{account_id}/mail/batch": {"ids": ["m1"], "action": "read"},
    "/ui/accounts/{account_id}/folders": {"name": "Projects"},
    "/ui/accounts/{account_id}/folders/change": {
        "folder": "archive",
        "name": "Papers",
        "was_name": "Archive",
    },
    "/ui/users/batch": {"user": ["{user_id}"], "action": "disable"},
    # Asks for the right first, filled so that nothing else could refuse it.
    "/ui/users/{user_id}/about": {"name": "renamed", "description": "By the walk"},
    "/ui/users/{user_id}/tokens/revoke": {"token": ["{token_id}"]},
    "/ui/users/{user_id}/connections/{app_id}/end": {},
    "/ui/webhooks": _HOOK_FORM,
    "/ui/webhooks/{webhook_id}": _HOOK_FORM,
}
