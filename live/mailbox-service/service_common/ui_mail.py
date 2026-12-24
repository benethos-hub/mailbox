"""The mail of ``live/mailbox-service/ui.py``: reading it through the pages, and writing
on the test accounts. Folders and drafts, and one mail from the first
test account to the second, each removed again."""

from __future__ import annotations

import re
import secrets
from urllib.parse import parse_qs, urlsplit

import httpx
from common.admin import csrf_of
from common.page import field
from common.run import Run, polled

# What every mail and draft of the check starts with, but a reply draft.
TITLE = "mailbox-service UI live check"
# The folder the check makes, renames and deletes.
FOLDER = "ui-live-check"
# What the service writes above a message it quotes.
QUOTED = "wrote:"
# The form of a message id the service gives an account of the test accounts.
MESSAGE_ID = r"msg_[0-9a-f]+"
# The form of a conversation's id.
THREAD_ID = r"thr_[0-9a-f]+"


def message_link(page: str, base: str, ids: str = MESSAGE_ID) -> re.Match[str] | None:
    """The first link of a list page to a message of the account at
    ``base``, such as ``/ui/accounts/acc_...``. Group ``path`` is the
    message's page, group ``id`` its id. A list hands itself on to the
    page in ``?list=``, which neither group holds."""
    return re.search(rf'href="(?P<path>{re.escape(base)}/mail/(?P<id>{ids}))["?]', page)


def thread_link(page: str, base: str, ids: str = THREAD_ID) -> re.Match[str] | None:
    """The first link of a list by conversations to a conversation of the
    account at ``base``. Groups as :func:`message_link`."""
    return re.search(
        rf'href="(?P<path>{re.escape(base)}/threads/(?P<id>{ids}))["?]', page
    )


def check_mail(run: Run, browser: httpx.Client, account_id: str) -> None:
    """Every inbox, one account's folders, a message and its original. Only
    reads. Nothing of the mail is printed."""
    together = browser.get("/ui/mail")
    run.check(
        "every inbox together",
        together.status_code == 200 and "notice warn" not in together.text,
    )
    folders = browser.get(f"/ui/accounts/{account_id}/mail")
    run.check(
        "the first test account's folders and inbox",
        folders.status_code == 200 and 'aria-label="Folders"' in folders.text,
    )
    found = message_link(folders.text, f"/ui/accounts/{account_id}")
    if not run.check("its inbox lists a message", found is not None):
        return
    assert found is not None
    message = browser.get(found["path"])
    run.check(
        "a message opens",
        message.status_code == 200 and "<dt>From</dt>" in message.text,
    )
    raw = browser.get(f"{found['path']}/raw")
    run.check(
        "its original downloads",
        raw.status_code == 200
        and raw.headers.get("content-disposition", "").startswith("attachment;"),
    )
    searched = browser.get(
        f"/ui/accounts/{account_id}/mail", params={"q": "zz-no-such-mail-zz"}
    )
    run.check("a search that finds nothing", "match the search" in searched.text)
    check_conversations(run, browser, account_id)


def check_conversations(run: Run, browser: httpx.Client, account_id: str) -> None:
    """The inbox by conversations, and the page of one."""
    listed = browser.get(
        f"/ui/accounts/{account_id}/mail",
        params={"folder": "inbox", "view": "threads"},
    )
    found = thread_link(listed.text, f"/ui/accounts/{account_id}")
    if not run.check(
        "the inbox by conversations", listed.status_code == 200 and found is not None
    ):
        return
    assert found is not None
    opened = browser.get(found["path"])
    run.check(
        "a conversation opens with its messages and their folders",
        opened.status_code == 200 and "<th>Folder</th>" in opened.text,
    )


def _find(
    browser: httpx.Client, account_id: str, folder: str, token: str, tries: int = 1
) -> str | None:
    """The page of the one message whose subject holds ``token``."""

    def look() -> str | None:
        listing = browser.get(
            f"/ui/accounts/{account_id}/mail",
            params={"folder": folder, "subject": token},
        ).text
        found = message_link(listing, f"/ui/accounts/{account_id}")
        return found["path"] if found is not None else None

    return polled(look, tries, 5)


def check_writing(
    run: Run,
    browser: httpx.Client,
    sender_id: str,
    receiver_id: str,
    receiver_email: str,
) -> None:
    """Folders and a draft on the first test account, which clean up after
    themselves, and one mail from the first test account to the second,
    deleted for good on both sides afterwards."""
    csrf = csrf_of(browser.get("/ui").text)
    base = f"/ui/accounts/{sender_id}"
    token = f"{TITLE} {secrets.token_hex(4)}"
    check_folders(run, browser, csrf, base)
    check_draft(run, browser, csrf, base, receiver_email, token)
    check_reply_draft(run, browser, csrf, base)
    check_sent_mail(run, browser, csrf, (sender_id, receiver_id), receiver_email, token)


def check_folders(run: Run, browser: httpx.Client, csrf: str, base: str) -> None:
    """A folder made, renamed and deleted."""
    created = browser.post(f"{base}/folders", data={"csrf_token": csrf, "name": FOLDER})
    folder = parse_qs(urlsplit(str(created.url)).query).get("folder", [""])[0]
    run.check("create a folder", f"{FOLDER} created." in created.text)
    renamed = browser.post(
        f"{base}/folders/change",
        data={
            "csrf_token": csrf,
            "folder": folder,
            "was_name": FOLDER,
            "name": f"{FOLDER}-2",
        },
    )
    run.check("rename it", "Renamed." in renamed.text)
    folder = parse_qs(urlsplit(str(renamed.url)).query).get("folder", [""])[0]
    deleted = browser.post(
        f"{base}/folders/delete", data={"csrf_token": csrf, "folder": folder}
    )
    run.check("delete it", "Folder deleted." in deleted.text)


def check_draft(
    run: Run,
    browser: httpx.Client,
    csrf: str,
    base: str,
    receiver_email: str,
    token: str,
) -> None:
    """A draft saved, changed and deleted, never sent."""
    draft = browser.post(
        f"{base}/compose",
        data={
            "csrf_token": csrf,
            "to": receiver_email,
            "subject": f"{token} draft",
            "text": "A draft from the UI live check.",
            "do": "save",
        },
    )
    run.check("save a draft", "Draft saved." in draft.text)
    edited = browser.post(
        str(draft.url.path),
        data={
            "csrf_token": csrf,
            "to": receiver_email,
            "subject": f"{token} draft",
            "text": "Changed.",
            "do": "save",
        },
    )
    run.check("change it", "Draft saved." in edited.text and "Changed." in edited.text)
    gone = browser.post(str(draft.url.path), data={"csrf_token": csrf, "do": "delete"})
    run.check("delete it", "Draft deleted." in gone.text)


def check_reply_draft(run: Run, browser: httpx.Client, csrf: str, base: str) -> None:
    """A reply draft to a message in the inbox: linked, changed as a
    whole, quoted once, deleted."""
    inbox = browser.get(f"{base}/mail").text
    original = message_link(inbox, base)
    if run.check("a message to answer", original is not None):
        assert original is not None
        reply = browser.post(
            f"{base}/compose",
            data={
                "csrf_token": csrf,
                "original": original["id"],
                "action": "reply",
                "text": "A reply draft of the UI live check.",
                "do": "save",
            },
        )
        run.check("save a reply draft", "stays linked" in reply.text)
        text = field(reply.text, "text") or ""
        run.check("the draft quotes the original", QUOTED in text)
        changed = browser.post(
            str(reply.url.path),
            data={
                "csrf_token": csrf,
                "to": field(reply.text, "to") or "",
                "subject": field(reply.text, "subject") or "",
                "text": text.replace("A reply", "Changed: a reply", 1),
                "do": "save",
            },
        )
        run.check("change it as a whole", "Draft saved." in changed.text)
        run.check("it stays linked", "stays linked" in changed.text)
        # In the form alone: the page shows the original beside it, which
        # may quote a message itself.
        now = field(changed.text, "text") or ""
        run.check("it holds the change", "Changed: a reply" in now)
        run.check("no second quote is added", now.count(QUOTED) == text.count(QUOTED))
        gone = browser.post(
            str(reply.url.path), data={"csrf_token": csrf, "do": "delete"}
        )
        run.check("delete it", "Draft deleted." in gone.text)


def check_sent_mail(
    run: Run,
    browser: httpx.Client,
    csrf: str,
    ids: tuple[str, str],
    receiver_email: str,
    token: str,
) -> None:
    """One mail from the first test account to the second: starred, read,
    with a keyword and without, deleted for good on both sides."""
    sender_id, receiver_id = ids
    base = f"/ui/accounts/{sender_id}"
    form = browser.get(f"{base}/compose").text
    key = field(form, "idempotency_key")
    sent = browser.post(
        f"{base}/compose",
        data={
            "csrf_token": csrf,
            "idempotency_key": key or "",
            "to": receiver_email,
            "subject": token,
            "text": "Sent by the UI live check; deleted again at once.",
            "do": "send",
        },
    )
    if not run.check(
        "send from the first test account to the second", "Sent." in sent.text
    ):
        return
    received = _find(browser, receiver_id, "inbox", token, tries=12)
    if run.check("it arrives", received is not None):
        assert received is not None
        check_received_mail(run, browser, csrf, received)
    copy = _find(browser, sender_id, "sent", token, tries=3)
    if run.check("the sent copy", copy is not None):
        assert copy is not None
        purged = browser.post(
            f"{copy}/delete", data={"csrf_token": csrf, "permanent": "1"}
        )
        run.check("delete the sent copy for good", "Deleted for good." in purged.text)


def check_received_mail(
    run: Run, browser: httpx.Client, csrf: str, received: str
) -> None:
    """The mail at the path ``received``: starred through the list, read,
    with a keyword and without, into the trash and deleted for good."""
    listed, _, message_id = received.rpartition("/")
    marked = browser.post(
        f"{listed}/batch",
        data={
            "csrf_token": csrf,
            "ids": message_id,
            "action": "star",
            "back": listed,
        },
    )
    run.check("star it through the list", "1 message starred." in marked.text)
    read = browser.post(f"{received}/flags", data={"csrf_token": csrf, "unread": "0"})
    run.check("mark it read", "Mark unread" in read.text)
    tagged = browser.post(
        f"{received}/keywords", data={"csrf_token": csrf, "add": "live-check"}
    )
    run.check(
        "give it a keyword",
        'aria-label="Remove the keyword live-check"' in tagged.text
        and 'role="alert"' not in tagged.text,
    )
    untagged = browser.post(
        f"{received}/keywords", data={"csrf_token": csrf, "remove": "live-check"}
    )
    run.check(
        "take the keyword away",
        "Remove the keyword live-check" not in untagged.text
        and 'role="alert"' not in untagged.text,
    )
    trashed = browser.post(f"{received}/delete", data={"csrf_token": csrf})
    run.check("move it to the trash", "Moved to the trash." in trashed.text)
    purged = browser.post(
        f"{received}/delete", data={"csrf_token": csrf, "permanent": "1"}
    )
    run.check("delete it for good", "Deleted for good." in purged.text)
