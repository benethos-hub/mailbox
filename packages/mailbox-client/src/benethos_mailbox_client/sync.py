"""``SyncMailboxClient``, the client for code without an event loop: it
sends the calls of ``endpoints`` with ``httpx.Client``, the same calls
``MailboxClient`` sends. Each method is one line, what it asks and what
it answers is described in ``endpoints``."""

from __future__ import annotations

from types import TracebackType

import httpx

from . import endpoints
from ._tls import shared_context
from .answers import api_error, read, translated
from .attachments import Collected, attachment
from .calls import Call, T, blocking, timeouts
from .environment import connection
from .models import Attachment


class SyncMailboxClient:
    """The REST API of mailbox-service, for code without an event loop. It
    takes the same arguments as ``MailboxClient`` and answers the same.

    ``base_url`` defaults to ``MAILBOX_SERVICE_URL``, ``token`` to
    ``MAILBOX_SERVICE_TOKEN``. Raises ``ConfigurationError`` without a
    token, and for http to another machine unless ``allow_http`` (else
    ``MAILBOX_SERVICE_ALLOW_HTTP``) allows it. ``transport`` is for tests,
    e.g. ``httpx.MockTransport``."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        allow_http: bool | None = None,
    ) -> None:
        found = connection(base_url, token, allow_http)
        self.base_url = found.base_url
        self._http = httpx.Client(
            base_url=found.base_url,
            headers=found.headers,
            timeout=timeouts(),
            transport=transport,
            trust_env=found.trust_env,
            verify=shared_context(found.trust_env),
        )

    def __enter__(self) -> SyncMailboxClient:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def send(self, call: Call[T]) -> T:
        """Send ``call`` and read its answer."""
        with translated(self.base_url, call.seconds, reads=call.reads):
            response = self._http.request(
                call.method,
                call.path,
                # None, not empty: httpx would drop the query of the path.
                params=call.params or None,
                json=call.json,
                headers=call.headers,
                timeout=call.timeouts,
            )
        return read(call, response)

    request = blocking(endpoints.request)

    # --- the caller -------------------------------------------------------------------

    get_me = blocking(endpoints.get_me)
    list_permissions = blocking(endpoints.list_permissions)

    # --- folders ----------------------------------------------------------------------

    list_folders = blocking(endpoints.list_folders)
    create_folder = blocking(endpoints.create_folder)
    update_folder = blocking(endpoints.update_folder)
    delete_folder = blocking(endpoints.delete_folder)

    # --- messages ---------------------------------------------------------------------

    list_messages = blocking(endpoints.list_messages)
    list_threads = blocking(endpoints.list_threads)
    get_thread = blocking(endpoints.get_thread)
    list_all_messages = blocking(endpoints.list_all_messages)
    list_changes = blocking(endpoints.list_changes)
    list_all_changes = blocking(endpoints.list_all_changes)
    get_message = blocking(endpoints.get_message)
    get_message_summaries = blocking(endpoints.get_message_summaries)
    get_message_raw = blocking(endpoints.get_message_raw)
    share_attachment = blocking(endpoints.share_attachment)
    update_message = blocking(endpoints.update_message)
    batch_messages = blocking(endpoints.batch_messages)
    update_messages = blocking(endpoints.update_messages)
    trash_messages = blocking(endpoints.trash_messages)
    delete_message = blocking(endpoints.delete_message)

    # --- drafts and sending -----------------------------------------------------------

    list_drafts = blocking(endpoints.list_drafts)
    create_draft = blocking(endpoints.create_draft)
    update_draft = blocking(endpoints.update_draft)
    delete_draft = blocking(endpoints.delete_draft)
    send_message = blocking(endpoints.send_message)
    send_draft = blocking(endpoints.send_draft)
    queue_message = blocking(endpoints.queue_message)
    queue_draft = blocking(endpoints.queue_draft)
    list_outbox = blocking(endpoints.list_outbox)
    get_outbox_job = blocking(endpoints.get_outbox_job)
    cancel_send = blocking(endpoints.cancel_send)

    # --- webhooks ---------------------------------------------------------------------

    list_webhooks = blocking(endpoints.list_webhooks)
    create_webhook = blocking(endpoints.create_webhook)
    get_webhook = blocking(endpoints.get_webhook)
    update_webhook = blocking(endpoints.update_webhook)
    renew_webhook_secret = blocking(endpoints.renew_webhook_secret)
    delete_webhook = blocking(endpoints.delete_webhook)

    # --- accounts ---------------------------------------------------------------------

    list_accounts = blocking(endpoints.list_accounts)
    create_account = blocking(endpoints.create_account)
    get_account = blocking(endpoints.get_account)
    update_account = blocking(endpoints.update_account)
    delete_account = blocking(endpoints.delete_account)
    verify_account = blocking(endpoints.verify_account)
    list_server_names = blocking(endpoints.list_server_names)

    # --- discovery and the sign-in with a code ----------------------------------------

    discover_account = blocking(endpoints.discover_account)
    start_device_oauth = blocking(endpoints.start_device_oauth)
    poll_device_oauth = blocking(endpoints.poll_device_oauth)

    # --- users ------------------------------------------------------------------------

    list_users = blocking(endpoints.list_users)
    create_user = blocking(endpoints.create_user)
    get_user = blocking(endpoints.get_user)
    update_user = blocking(endpoints.update_user)
    delete_user = blocking(endpoints.delete_user)
    set_password = blocking(endpoints.set_password)

    # --- tokens -----------------------------------------------------------------------

    list_tokens = blocking(endpoints.list_tokens)
    create_token = blocking(endpoints.create_token)
    revoke_token = blocking(endpoints.revoke_token)

    # --- connected apps ---------------------------------------------------------------

    list_connections = blocking(endpoints.list_connections)
    end_connection = blocking(endpoints.end_connection)

    # --- roles ------------------------------------------------------------------------

    list_roles = blocking(endpoints.list_roles)
    create_role = blocking(endpoints.create_role)
    get_role = blocking(endpoints.get_role)
    replace_role = blocking(endpoints.replace_role)
    delete_role = blocking(endpoints.delete_role)

    # --- the second factor ------------------------------------------------------------

    get_second_factor = blocking(endpoints.get_second_factor)
    remove_second_factor = blocking(endpoints.remove_second_factor)
    remove_totp_device = blocking(endpoints.remove_totp_device)
    remove_passkey = blocking(endpoints.remove_passkey)

    # --- the audit --------------------------------------------------------------------

    list_activity = blocking(endpoints.list_activity)

    # --- the audit of sends -----------------------------------------------------------

    list_sends = blocking(endpoints.list_sends)
    list_all_sends = blocking(endpoints.list_all_sends)

    # --- the service ------------------------------------------------------------------

    get_status = blocking(endpoints.get_status)
    get_metrics = blocking(endpoints.get_metrics)
    get_settings = blocking(endpoints.get_settings)
    health = blocking(endpoints.health)
    get_health = blocking(endpoints.get_health)

    # --- attachments ------------------------------------------------------------------

    def get_attachment(
        self, account_id: str, message_id: str, attachment_id: str, max_bytes: int
    ) -> Attachment:
        """The attachment's bytes up to ``max_bytes``, with its type, charset
        and file name. Reading stops where the limit is passed."""
        call = endpoints.get_attachment(account_id, message_id, attachment_id)
        collected = Collected(max_bytes)
        with translated(self.base_url, call.seconds, reads=call.reads):
            with self._http.stream(
                call.method, call.path, timeout=call.timeouts
            ) as response:
                if not response.is_success:
                    response.read()
                    raise api_error(response, reads=call.reads)
                for chunk in response.iter_bytes():
                    if not collected.add(chunk):
                        break
        return attachment(response.headers, collected)
