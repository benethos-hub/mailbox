"""``MailboxClient``, the client for async code: it sends the calls of
``endpoints`` with ``httpx.AsyncClient``. Each method is one line, what
it asks and what it answers is described in ``endpoints``."""

from __future__ import annotations

from types import TracebackType

import httpx

from . import endpoints
from ._tls import shared_context
from .answers import api_error, read, translated
from .attachments import Collected, attachment
from .calls import Call, T, awaiting, timeouts
from .environment import connection
from .models import Attachment


class MailboxClient:
    """The REST API of mailbox-service, for async code.

    ``base_url`` defaults to ``MAILBOX_SERVICE_URL``, ``token`` to
    ``MAILBOX_SERVICE_TOKEN``. Raises ``ConfigurationError`` without a
    token, and for http to another machine unless ``allow_http`` (else
    ``MAILBOX_SERVICE_ALLOW_HTTP``) allows it. ``transport`` is for tests,
    e.g. ``httpx.MockTransport``."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        allow_http: bool | None = None,
    ) -> None:
        found = connection(base_url, token, allow_http)
        self.base_url = found.base_url
        self._http = httpx.AsyncClient(
            base_url=found.base_url,
            headers=found.headers,
            timeout=timeouts(),
            transport=transport,
            trust_env=found.trust_env,
            verify=shared_context(found.trust_env),
        )

    async def __aenter__(self) -> MailboxClient:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def send(self, call: Call[T]) -> T:
        """Send ``call`` and read its answer."""
        with translated(self.base_url, call.seconds, reads=call.reads):
            response = await self._http.request(
                call.method,
                call.path,
                # None, not empty: httpx would drop the query of the path.
                params=call.params or None,
                json=call.json,
                headers=call.headers,
                timeout=call.timeouts,
            )
        return read(call, response)

    request = awaiting(endpoints.request)

    # --- the caller -------------------------------------------------------------------

    get_me = awaiting(endpoints.get_me)
    list_permissions = awaiting(endpoints.list_permissions)

    # --- folders ----------------------------------------------------------------------

    list_folders = awaiting(endpoints.list_folders)
    create_folder = awaiting(endpoints.create_folder)
    update_folder = awaiting(endpoints.update_folder)
    delete_folder = awaiting(endpoints.delete_folder)

    # --- messages ---------------------------------------------------------------------

    list_messages = awaiting(endpoints.list_messages)
    list_threads = awaiting(endpoints.list_threads)
    get_thread = awaiting(endpoints.get_thread)
    list_all_messages = awaiting(endpoints.list_all_messages)
    list_changes = awaiting(endpoints.list_changes)
    list_all_changes = awaiting(endpoints.list_all_changes)
    get_message = awaiting(endpoints.get_message)
    get_message_summaries = awaiting(endpoints.get_message_summaries)
    get_message_raw = awaiting(endpoints.get_message_raw)
    share_attachment = awaiting(endpoints.share_attachment)
    update_message = awaiting(endpoints.update_message)
    batch_messages = awaiting(endpoints.batch_messages)
    update_messages = awaiting(endpoints.update_messages)
    trash_messages = awaiting(endpoints.trash_messages)
    delete_message = awaiting(endpoints.delete_message)

    # --- drafts and sending -----------------------------------------------------------

    list_drafts = awaiting(endpoints.list_drafts)
    create_draft = awaiting(endpoints.create_draft)
    update_draft = awaiting(endpoints.update_draft)
    delete_draft = awaiting(endpoints.delete_draft)
    send_message = awaiting(endpoints.send_message)
    send_draft = awaiting(endpoints.send_draft)
    queue_message = awaiting(endpoints.queue_message)
    queue_draft = awaiting(endpoints.queue_draft)
    list_outbox = awaiting(endpoints.list_outbox)
    get_outbox_job = awaiting(endpoints.get_outbox_job)
    cancel_send = awaiting(endpoints.cancel_send)

    # --- webhooks ---------------------------------------------------------------------

    list_webhooks = awaiting(endpoints.list_webhooks)
    create_webhook = awaiting(endpoints.create_webhook)
    get_webhook = awaiting(endpoints.get_webhook)
    update_webhook = awaiting(endpoints.update_webhook)
    renew_webhook_secret = awaiting(endpoints.renew_webhook_secret)
    delete_webhook = awaiting(endpoints.delete_webhook)

    # --- accounts ---------------------------------------------------------------------

    list_accounts = awaiting(endpoints.list_accounts)
    create_account = awaiting(endpoints.create_account)
    get_account = awaiting(endpoints.get_account)
    update_account = awaiting(endpoints.update_account)
    delete_account = awaiting(endpoints.delete_account)
    verify_account = awaiting(endpoints.verify_account)
    list_server_names = awaiting(endpoints.list_server_names)

    # --- discovery and the sign-in with a code ----------------------------------------

    discover_account = awaiting(endpoints.discover_account)
    start_device_oauth = awaiting(endpoints.start_device_oauth)
    poll_device_oauth = awaiting(endpoints.poll_device_oauth)

    # --- users ------------------------------------------------------------------------

    list_users = awaiting(endpoints.list_users)
    create_user = awaiting(endpoints.create_user)
    get_user = awaiting(endpoints.get_user)
    update_user = awaiting(endpoints.update_user)
    delete_user = awaiting(endpoints.delete_user)
    set_password = awaiting(endpoints.set_password)

    # --- tokens -----------------------------------------------------------------------

    list_tokens = awaiting(endpoints.list_tokens)
    create_token = awaiting(endpoints.create_token)
    revoke_token = awaiting(endpoints.revoke_token)

    # --- connected apps ---------------------------------------------------------------

    list_connections = awaiting(endpoints.list_connections)
    end_connection = awaiting(endpoints.end_connection)

    # --- roles ------------------------------------------------------------------------

    list_roles = awaiting(endpoints.list_roles)
    create_role = awaiting(endpoints.create_role)
    get_role = awaiting(endpoints.get_role)
    replace_role = awaiting(endpoints.replace_role)
    delete_role = awaiting(endpoints.delete_role)

    # --- the second factor ------------------------------------------------------------

    get_second_factor = awaiting(endpoints.get_second_factor)
    remove_second_factor = awaiting(endpoints.remove_second_factor)
    remove_totp_device = awaiting(endpoints.remove_totp_device)
    remove_passkey = awaiting(endpoints.remove_passkey)

    # --- the audit --------------------------------------------------------------------

    list_activity = awaiting(endpoints.list_activity)

    # --- the audit of sends -----------------------------------------------------------

    list_sends = awaiting(endpoints.list_sends)
    list_all_sends = awaiting(endpoints.list_all_sends)

    # --- the service ------------------------------------------------------------------

    get_status = awaiting(endpoints.get_status)
    get_metrics = awaiting(endpoints.get_metrics)
    get_settings = awaiting(endpoints.get_settings)
    health = awaiting(endpoints.health)
    get_health = awaiting(endpoints.get_health)

    # --- attachments ------------------------------------------------------------------

    async def get_attachment(
        self, account_id: str, message_id: str, attachment_id: str, max_bytes: int
    ) -> Attachment:
        """The attachment's bytes up to ``max_bytes``, with its type, charset
        and file name. Reading stops where the limit is passed."""
        call = endpoints.get_attachment(account_id, message_id, attachment_id)
        collected = Collected(max_bytes)
        with translated(self.base_url, call.seconds, reads=call.reads):
            async with self._http.stream(
                call.method, call.path, timeout=call.timeouts
            ) as response:
                if not response.is_success:
                    await response.aread()
                    raise api_error(response, reads=call.reads)
                async for chunk in response.aiter_bytes():
                    if not collected.add(chunk):
                        break
        return attachment(response.headers, collected)
