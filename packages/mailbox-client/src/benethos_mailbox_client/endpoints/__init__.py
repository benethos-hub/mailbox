"""Each endpoint of the API the client knows, described once: the
request it makes and how its answer becomes a record of ``models``, one
module per resource of the API.

A function here sends nothing. It answers a ``Call``, which ``client``
and ``sync`` send. Nothing above this package spells out a path, a query
name or a field of the API.
"""

from __future__ import annotations

from .accounts import (
    create_account,
    delete_account,
    get_account,
    list_accounts,
    list_server_names,
    update_account,
    verify_account,
)
from .attachments import get_attachment, share_attachment
from .audit import list_activity
from .changes import list_all_changes, list_changes
from .compose import message_body
from .discovery import discover_account, poll_device_oauth, start_device_oauth
from .drafts import create_draft, delete_draft, list_drafts, update_draft
from .factors import (
    get_second_factor,
    remove_passkey,
    remove_second_factor,
    remove_totp_device,
)
from .folders import create_folder, delete_folder, list_folders, update_folder
from .generic import request
from .health import get_health, health
from .me import get_me, list_permissions
from .messages import (
    batch_messages,
    delete_message,
    get_message,
    get_message_raw,
    get_message_summaries,
    list_all_messages,
    list_messages,
    trash_messages,
    update_message,
    update_messages,
)
from .outbox import cancel_send, get_outbox_job, list_outbox
from .roles import create_role, delete_role, get_role, list_roles, replace_role
from .sending import queue_draft, queue_message, send_draft, send_message
from .sends import list_all_sends, list_sends
from .settings import get_settings
from .status import get_metrics, get_status
from .threads import get_thread, list_threads
from .tokens import (
    create_token,
    end_connection,
    list_connections,
    list_tokens,
    revoke_token,
)
from .users import (
    create_user,
    delete_user,
    get_user,
    list_users,
    set_password,
    update_user,
)
from .webhooks import (
    create_webhook,
    delete_webhook,
    get_webhook,
    list_webhooks,
    renew_webhook_secret,
    update_webhook,
)

__all__ = [
    "health",
    "get_health",
    "list_permissions",
    "get_status",
    "get_metrics",
    "get_settings",
    "list_all_sends",
    "list_sends",
    "list_outbox",
    "get_outbox_job",
    "cancel_send",
    "list_activity",
    "create_webhook",
    "delete_webhook",
    "get_webhook",
    "list_webhooks",
    "get_second_factor",
    "remove_second_factor",
    "remove_passkey",
    "remove_totp_device",
    "create_role",
    "delete_role",
    "get_role",
    "list_roles",
    "replace_role",
    "create_token",
    "list_tokens",
    "list_connections",
    "end_connection",
    "revoke_token",
    "create_user",
    "delete_user",
    "get_user",
    "list_users",
    "set_password",
    "update_user",
    "discover_account",
    "poll_device_oauth",
    "start_device_oauth",
    "create_account",
    "delete_account",
    "get_account",
    "list_accounts",
    "update_account",
    "verify_account",
    "list_server_names",
    "create_draft",
    "create_folder",
    "delete_draft",
    "delete_folder",
    "delete_message",
    "get_attachment",
    "get_me",
    "get_message",
    "get_message_summaries",
    "get_message_raw",
    "list_all_changes",
    "list_all_messages",
    "update_message",
    "batch_messages",
    "list_changes",
    "list_drafts",
    "list_folders",
    "list_messages",
    "list_threads",
    "get_thread",
    "message_body",
    "renew_webhook_secret",
    "request",
    "send_draft",
    "send_message",
    "queue_message",
    "queue_draft",
    "share_attachment",
    "trash_messages",
    "update_draft",
    "update_folder",
    "update_messages",
    "update_webhook",
]
