"""The mail of the Gmail live check. A keyword set on the copy in Sent,
read in a list and the message, no folder for it, kept by a move, named
by the change feed and taken off again. The service keeps it as the
label ``Keywords/mailbox-live``, which the check leaves in the account
for the next run: the folder routes do not reach a keyword's label. And
a mail archived by the role ``archive``, which Gmail has no folder for."""

from __future__ import annotations

import httpx
from common.mail import feed_types
from common.run import Run

from benethos_mailbox_client import SyncMailboxClient

# A keyword of this check alone, set and taken off again.
KEYWORD = "mailbox-live"


def keyword(
    run: Run,
    client: httpx.Client,
    mailbox: SyncMailboxClient,
    account: tuple[str, str],
    message: tuple[str, str],
    wait: float,
) -> None:
    """``account``: the Gmail test account's id and the API path below
    which it is reached. ``message``: the id and the subject of a mail of
    the check in Sent. ``wait``: how long the change feed may take."""
    gmail_id, base = account
    message_id, subject = message
    url = f"{base}/messages/{message_id}"
    since = client.get(f"{base}/changes").json()["state"]
    tagged = client.patch(url, json={"add_keywords": [KEYWORD]})
    if not run.check(
        "a keyword set",
        tagged.status_code == 200 and KEYWORD in tagged.json().get("keywords", []),
        f"{tagged.status_code} {tagged.text[:120]}",
    ):
        return
    listed = client.get(
        f"{base}/messages", params={"folder": "sent", "subject": subject}
    ).json()
    in_list = [m for m in listed.get("items", []) if m["id"] == message_id]
    run.check(
        "the keyword in the list and the message",
        bool(in_list)
        and KEYWORD in in_list[0].get("keywords", [])
        and KEYWORD in client.get(url).json().get("keywords", []),
    )
    names = {f.get("name") for f in client.get(f"{base}/folders").json()}
    run.check("no folder for it", not {KEYWORD, "Keywords"} & names)
    moved = client.patch(url, json={"folder_ids": ["ALL_MAIL"]})
    run.check(
        "a move keeps it",
        moved.status_code == 200 and KEYWORD in moved.json().get("keywords", []),
        str(moved.status_code),
    )
    types = feed_types(mailbox, gmail_id, since, message_id, wait=wait)
    run.check(
        "the change feed names the mail (Gmail history)",
        "message.updated" in types,
        " ".join(types) or "nothing",
    )
    taken = client.patch(url, json={"remove_keywords": [KEYWORD]})
    run.check(
        "the keyword taken off",
        taken.status_code == 200 and KEYWORD not in taken.json().get("keywords", []),
    )


def archived(run: Run, client: httpx.Client, url: str, message_id: str) -> None:
    """A mail of the inbox moved to the role ``archive``: Gmail has no
    archive folder, so it lands in All Mail alone, under the same id, and
    is moved back into the inbox."""
    moved = client.patch(url, json={"folder_ids": ["archive"]})
    body = moved.json() if moved.status_code == 200 else {}
    run.check(
        "archived by the role: in All Mail alone, the same id",
        body.get("folder_ids") == ["ALL_MAIL"] and body.get("id") == message_id,
        f"{moved.status_code} {' '.join(body.get('folder_ids', []))}",
    )
    back = client.patch(url, json={"folder_ids": ["inbox"]})
    run.check(
        "and back in the inbox",
        back.status_code == 200 and "INBOX" in back.json().get("folder_ids", []),
    )
