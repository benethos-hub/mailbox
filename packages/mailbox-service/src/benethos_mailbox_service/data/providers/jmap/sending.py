"""Sending through JMAP (RFC 8621 7): the message is stored in the
drafts folder, submitted, and moved to the sent folder once the server
took it. Without a sent folder no copy is kept."""

from __future__ import annotations

from contextlib import suppress
from typing import Any

from ....errors import (
    ConflictError,
    MailboxServiceError,
    NotSupportedError,
    OutcomeUnknownError,
    ProviderError,
)
from ...models import Folder, FolderRole, MessageSummary, SentMessage
from ...protocols import jmap
from .. import rules
from . import mappers
from .api import JmapAccount
from .shapes import Identity

WITH_SUBMISSION = (jmap.CORE, jmap.MAIL, jmap.SUBMISSION)


async def send(
    account: JmapAccount, raw: bytes, sender: str, recipients: list[str]
) -> SentMessage:
    """The recipients go in the envelope, Bcc among them: the source
    names none of those."""
    with rules.before_the_send():
        session = await account.client.session()
        if not session.offers(jmap.SUBMISSION):
            raise NotSupportedError("the JMAP server offers no sending for this login")
        folders = await account.folders()
        drafts = rules.role_folder(folders, FolderRole.DRAFTS)
        sent = rules.role_folder(folders, FolderRole.SENT)
        holder = drafts or sent
        if holder is None:
            raise ConflictError("the account has no drafts or sent folder to send from")
        identity = await _identity(account, sender)
        blob = await account.upload(raw)
    answers = await account.call(
        _imported(session.account_id, blob, holder),
        (
            "EmailSubmission/set",
            _submission(session.account_id, identity, sender, recipients, holder, sent),
            "s",
        ),
        using=WITH_SUBMISSION,
        sends=True,
    )
    email_id = _stored(answers)
    failed = _submission_failure(answers)
    if isinstance(failed, OutcomeUnknownError):
        raise failed
    if failed is not None:
        await _destroy_unsent(account, email_id)
        raise failed
    # Sent: from here on nothing may fail, or a client would send again.
    return await _sent_copy(account, email_id, sent)


async def find_sent(account: JmapAccount, message_id_header: str) -> bool:
    """Whether the sent folder holds a message with this Message-ID. A
    message the server holds to send is a draft, in the drafts folder or,
    where the account has none, in the sent folder. Without a
    sent folder there is no place to look: neither yes nor no would be
    true."""
    sent = rules.role_folder(await account.folders(), FolderRole.SENT)
    if sent is None:
        raise rules.no_folder(FolderRole.SENT)
    found = await account.one(
        "Email/query",
        {
            "filter": {
                "inMailbox": sent.id,
                "header": ["Message-ID", message_id_header],
                "notKeyword": mappers.DRAFT,
            },
            "limit": 1,
        },
        jmap.Queried,
    )
    return bool(found.ids)


def _imported(owner: str, blob: str, holder: Folder) -> jmap.Invocation:
    """The ``Email/import`` of the message to send, as ``#m``, into the
    folder that holds it until it is sent: a draft until then, in the sent
    folder as well."""
    keywords = {mappers.SEEN: True, mappers.DRAFT: True}
    email = {"blobId": blob, "mailboxIds": {holder.id: True}, "keywords": keywords}
    return ("Email/import", {"accountId": owner, "emails": {"m": email}}, "i")


def _stored(answers: list[jmap.Invocation]) -> str:
    """The id of the message the server stored to send."""
    imported = jmap.read(answers, "i", jmap.SetResult)
    refused = imported.not_created.get("m")
    if refused is not None:
        raise jmap.set_error(refused, "message")
    stored = imported.created.get("m")
    if stored is None:
        raise ProviderError("the JMAP server did not store the message to send")
    return stored.id


async def _sent_copy(
    account: JmapAccount, email_id: str, sent: Folder | None
) -> SentMessage:
    """The copy in the sent folder. A failure to read it is noted, never
    raised: the message is sent."""
    if sent is None:
        return SentMessage()

    async def copy() -> MessageSummary:
        found = await account.email(email_id, mappers.SUMMARY_PROPERTIES)
        return mappers.summary(found, account.trust)

    return await rules.sent(copy)


def _submission(
    owner: str,
    identity: str,
    sender: str,
    recipients: list[str],
    holder: Folder,
    sent: Folder | None,
) -> dict[str, Any]:
    """The ``EmailSubmission/set`` of the message imported as ``#m``: it
    goes to the sent folder once sent and is no draft any more, or away
    without one."""
    submission: dict[str, Any] = {
        "accountId": owner,
        "create": {
            "s": {
                "identityId": identity,
                "emailId": "#m",
                "envelope": {
                    "mailFrom": {"email": sender},
                    "rcptTo": [{"email": r} for r in recipients],
                },
            }
        },
    }
    if sent is None:
        submission["onSuccessDestroyEmail"] = ["#s"]
    else:
        update: dict[str, Any] = {f"keywords/{mappers.DRAFT}": None}
        if holder is not sent:
            update[f"mailboxIds/{holder.id}"] = None
            update[f"mailboxIds/{sent.id}"] = True
        submission["onSuccessUpdateEmail"] = {"#s": update}
    return submission


async def _identity(account: JmapAccount, sender: str) -> str:
    """The identity to send as: the one with the sender's address, else
    one for the sender's domain, else the first."""
    owner = await account.id()
    answers = await account.call(
        ("Identity/get", {"accountId": owner, "ids": None}, "0"),
        using=WITH_SUBMISSION,
    )
    identities = jmap.read(answers, "0", jmap.Got[Identity]).items
    if not identities:
        raise ConflictError("the JMAP account has no identity to send as")
    wanted = sender.lower()
    domain = "*@" + wanted.rpartition("@")[2]
    for match in (wanted, domain):
        for identity in identities:
            if (identity.email or "").lower() == match:
                return identity.id
    return identities[0].id


async def _destroy_unsent(account: JmapAccount, email_id: str) -> None:
    """Remove a message that was stored to be sent and was not."""
    # A stray draft is better than hiding why the send failed.
    with suppress(MailboxServiceError):
        await account.one("Email/set", {"destroy": [email_id]}, jmap.Anything)


def _submission_failure(answers: list[jmap.Invocation]) -> MailboxServiceError | None:
    """Why the server did not take the message, None when it did. An error
    of the method says that nothing was done (RFC 8620 3.6.2), but for
    ``serverPartialFail``. That and an answer nobody can read leave it
    open."""
    try:
        submitted = jmap.read(answers, "s", jmap.SetResult)
    except MailboxServiceError as exc:
        if jmap.error_type(answers, "s") in (None, "serverPartialFail"):
            return OutcomeUnknownError(exc.message)
        return exc
    refused = submitted.not_created.get("s")
    if refused is not None:
        return jmap.set_error(refused, "message")
    if "s" not in submitted.created:
        return OutcomeUnknownError(
            "the JMAP server did not say whether it sent the message"
        )
    return None
