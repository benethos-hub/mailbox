"""Webhooks: register, list, change and remove (CONCEPT 6.5).

A webhook belongs to the user who created it, who alone changes it. It
hears of the accounts that user may read, checked again at every
delivery, so a right taken away also stops the webhook. The signing
secret is shown once, when the webhook is created or given a new one,
and kept sealed with the data key.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import SecretStr

# Named apart from a secret of its own.
from benethos_mailbox_common.values import secret as secret_values

from ...common.clock import utc_now
from ...common.names import breaks_line
from ...common.urls import host_of
from ...data.models import (
    CreatedWebhook,
    Webhook,
    WebhookCreate,
    WebhookDetail,
    WebhookPost,
    WebhookSecret,
    WebhookUpdate,
)
from ...data.secrets import CredentialVault
from ...data.storage import Delivery, WebhookRecord, WebhookRepository
from ...errors import BadRequestError, ForbiddenError, missing
from ..activity import ActivityLog, Actor
from ..activity import webhooks as said
from ..changes import ChangeFeed
from ..rights import Access

# Every secret starts so, so a person can tell what it is.
SECRET_PREFIX = "whsec_"


def sealed_label(webhook_id: str) -> str:
    """What a webhook's secret is bound to when sealed."""
    return f"webhook:{webhook_id}"


@dataclass(frozen=True, slots=True)
class WebhookCounts:
    """The webhooks of every user, counted for the figures of the
    service."""

    total: int
    # Those whose last post failed.
    failing: int


class WebhookService:
    def __init__(
        self,
        repository: WebhookRepository,
        vault: CredentialVault,
        changes: ChangeFeed,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
    ) -> None:
        self._repository = repository
        self._vault = vault
        self._changes = changes
        self._clock = clock
        self._activity = activity or ActivityLog(clock)

    def create_webhook(self, access: Access, request: WebhookCreate) -> CreatedWebhook:
        access.require("create_webhook")
        _require_no_connection(access)
        _check_url(request.url)
        for account_id in request.accounts or []:
            _check_account_id(account_id)
            access.require("list_changes", account_id)
        webhook_id = secret_values.new_id("whk")
        secret = SECRET_PREFIX + secret_values.token()
        webhook = Webhook(
            id=webhook_id,
            url=request.url,
            events=list(dict.fromkeys(request.events)),
            accounts=(
                list(dict.fromkeys(request.accounts))
                if request.accounts is not None
                else None
            ),
            user_id=access.user_id,
            created_at=self._clock(),
        )
        sealed = self._vault.seal(sealed_label(webhook_id), SecretStr(secret))
        # It hears of what happens from now on.
        delivery = Delivery(cursor=self._changes.last())
        with self._activity.atomic():
            self._repository.add(WebhookRecord(webhook, sealed, delivery))
            self._activity.record(
                said.WebhookCreated(
                    by=Actor.of(access),
                    webhook_id=webhook_id,
                    host=_host(webhook.url),
                    events=tuple(webhook.events),
                    accounts=len(webhook.accounts)
                    if webhook.accounts is not None
                    else None,
                )
            )
        return CreatedWebhook(**webhook.model_dump(), secret=secret)

    def list_webhooks(
        self,
        access: Access,
        *,
        url: str | None = None,
        account: str | None = None,
        failing: bool | None = None,
    ) -> list[Webhook]:
        """The caller's own webhooks. The others narrow the list: a part
        of the URL regardless of case, an account it hears of, whether its
        last post failed."""
        access.require("list_webhooks")
        wanted = (url or "").casefold()
        return [
            hook
            for hook in (r.webhook for r in self._repository.list())
            if hook.user_id == access.user_id
            and wanted in hook.url.casefold()
            and (account is None or hook.accounts is None or account in hook.accounts)
            and (failing is None or (hook.last_error is not None) == failing)
        ]

    def counts(self, access: Access) -> WebhookCounts:
        """How many webhooks there are, of every user, and how many of
        them fail."""
        access.require("get_metrics")
        hooks = [record.webhook for record in self._repository.list()]
        failing = sum(1 for hook in hooks if hook.last_error is not None)
        return WebhookCounts(total=len(hooks), failing=failing)

    def get_webhook(self, access: Access, webhook_id: str) -> WebhookDetail:
        """One of the caller's own webhooks, with its last posts, newest
        first."""
        access.require("get_webhook")
        hook = self._own(access, webhook_id).webhook
        return WebhookDetail(
            **hook.model_dump(),
            deliveries=[
                WebhookPost(
                    delivery_id=a.delivery_id,
                    at=a.at,
                    events=a.events,
                    status=a.status,
                    error=a.error,
                )
                for a in self._repository.attempts(webhook_id)
            ],
        )

    def update_webhook(
        self, access: Access, webhook_id: str, request: WebhookUpdate
    ) -> Webhook:
        """Where one of the caller's webhooks posts and what. A field left
        out stays, ``accounts`` set to None is every account the caller may
        read. Its deliveries and its secret stay."""
        access.require("update_webhook")
        _require_no_connection(access)
        hook = self._own(access, webhook_id).webhook
        given = request.model_fields_set
        for name in ("url", "events"):
            if name in given and getattr(request, name) is None:
                raise BadRequestError(f"the webhook's {name} cannot be null", name)
        url = request.url if request.url is not None else hook.url
        events = list(dict.fromkeys(request.events or hook.events))
        accounts = hook.accounts
        if "accounts" in given:
            accounts = (
                list(dict.fromkeys(request.accounts))
                if request.accounts is not None
                else None
            )
        _check_url(url)
        # Only an account added needs the right. One the owner can no
        # longer read stays and hears nothing: each post is filtered.
        for account_id in accounts or []:
            if account_id not in (hook.accounts or []):
                _check_account_id(account_id)
                access.require("list_changes", account_id)
        changed = tuple(
            name
            for name, value in (
                ("url", url),
                ("events", events),
                ("accounts", accounts),
            )
            if getattr(hook, name) != value
        )
        if not changed:
            return hook
        with self._activity.atomic():
            self._repository.change(
                webhook_id, url=url, events=events, accounts=accounts
            )
            self._activity.record(
                said.WebhookChanged(
                    by=Actor.of(access),
                    webhook_id=webhook_id,
                    host=_host(url),
                    changed=changed,
                )
            )
        return self._repository.get(webhook_id).webhook

    def renew_webhook_secret(self, access: Access, webhook_id: str) -> WebhookSecret:
        """A new signing secret for one of the caller's webhooks, shown this
        once. The one before stops at once: the next post is signed with the
        new one."""
        access.require("renew_webhook_secret")
        _require_no_connection(access)
        hook = self._own(access, webhook_id).webhook
        secret = SECRET_PREFIX + secret_values.token()
        sealed = self._vault.seal(sealed_label(webhook_id), SecretStr(secret))
        with self._activity.atomic():
            self._repository.set_secret(webhook_id, sealed)
            self._activity.record(
                said.SecretRenewed(
                    by=Actor.of(access), webhook_id=webhook_id, host=_host(hook.url)
                )
            )
        return WebhookSecret(webhook_id=webhook_id, secret=secret)

    def delete_webhook(self, access: Access, webhook_id: str) -> None:
        access.require("delete_webhook")
        hook = self._own(access, webhook_id).webhook
        with self._activity.atomic():
            self._repository.delete(webhook_id)
            self._activity.record(
                said.WebhookRemoved(
                    by=Actor.of(access), webhook_id=webhook_id, host=_host(hook.url)
                )
            )

    def account_removed(self, access: Access, account_id: str) -> None:
        """An account removed leaves the account lists of webhooks. A list
        left empty stays an empty list, never None, which would be every
        account: the webhook stays and hears nothing. Called in the
        removal's atomic step, with its caller as the actor."""
        by = Actor.of(access)
        with self._activity.atomic():
            for record in self._repository.list():
                hook = record.webhook
                if hook.accounts is None or account_id not in hook.accounts:
                    continue
                rest = [named for named in hook.accounts if named != account_id]
                self._repository.change(
                    hook.id, url=hook.url, events=hook.events, accounts=rest
                )
                self._activity.record(
                    said.WebhookChanged(
                        by=by,
                        webhook_id=hook.id,
                        host=_host(hook.url),
                        changed=("accounts",),
                    )
                )

    def _own(self, access: Access, webhook_id: str) -> WebhookRecord:
        """Another user's webhook answers as if it did not exist."""
        record = self._repository.get(webhook_id)
        if record.webhook.user_id != access.user_id:
            raise missing("webhook", webhook_id)
        return record


def _host(url: str) -> str:
    """The host a webhook posts to, for the log: never the whole URL,
    which may carry a key."""
    return host_of(url) or "an unknown host"


def _require_no_connection(access: Access) -> None:
    """Refuses a connected app (decided 2026-12-22): a webhook belongs to
    its user, so one the app made or turned to another address would go on
    posting after the connection ended."""
    if access.connection is not None:
        raise ForbiddenError("a connected app cannot make or change a webhook")


def _check_account_id(account_id: str) -> None:
    """A webhook may name any id its owner's grant covers, and the list of
    webhooks shows it: one it cannot write would fail that list."""
    broken = breaks_line("the id of an account", account_id)
    if broken is not None:
        raise BadRequestError(broken, "accounts")


def _check_url(url: str) -> None:
    """http or https with a host, no character nobody sees, and no
    credentials in it. A host in the local network is allowed: webhooks
    are registered on purpose."""
    broken = breaks_line("the webhook url", url)
    if broken is not None:
        raise BadRequestError(broken, "url")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise BadRequestError("the webhook url is not a url", "url") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BadRequestError(
            "the webhook url must be http or https, with a host", "url"
        )
    if parts.username is not None or parts.password is not None:
        raise BadRequestError("the webhook url must not carry credentials", "url")
    if port == 0:
        raise BadRequestError("the webhook url has no valid port", "url")
