"""Where a copy of ``clone.py`` goes: a Stalwart that holds it and a
mailbox service that connects it, by default those of the live setup,
otherwise those a target file names. The folder of each copy, its account
in Stalwart, its account and user in the service, the settings of the
agents for it, and their removal."""

from __future__ import annotations

import base64
import imaplib
import json
import shutil
import ssl
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from common.admin import made_user, ui_sign_in, ui_token
from common.envfile import read_env_file

from benethos_mailbox_client import ApiError, SyncMailboxClient

from .settings import LIVE, LIVE_PORT, LOOPBACK
from .stalwart import test_ca_context

# The keys of a target file, and their values for the live setup. A path
# counts from the folder of the file that names it, here from the setup.
DEFAULTS = {
    "CLONE_DIR": "secrets/clone",
    "STALWART_URL": "http://127.0.0.1:38080",
    "STALWART_ADMIN": "secrets/stalwart-admin",
    "STALWART_IMAPS_HOST": "127.0.0.1",
    "STALWART_IMAPS_PORT": "38993",
    "STALWART_CA": "secrets/tls/ca.pem",
    "DOMAIN": "agents.test",
    "SERVICE_URL": f"http://127.0.0.1:{LIVE_PORT}",
    "SERVICE_ADMIN": "secrets/service-admin",
    "SERVICE_MAIL_HOST": "mail.agents.test",
    "SERVICE_IMAP_PORT": "993",
    "SERVICE_SMTP_PORT": "465",
    "AGENT_ENV": "secrets/agent.env",
}
RIGHTS = ["mail.read", "mail.write", "drafts"]
# The settings of the agents' file a copy shares: the model gateway.
SHARED = (
    "MAILBOX_AGENTS_GATEWAY_URL",
    "MAILBOX_AGENTS_GATEWAY_KEY",
    "MAILBOX_AGENTS_MODEL",
    "MAILBOX_AGENTS_GATEWAY_TIMEOUT_SECONDS",
)


@dataclass(frozen=True)
class Target:
    """The Stalwart and the service a copy goes to."""

    folder: Path  # where the folders of the copies are
    stalwart_url: str
    stalwart_admin: Path  # a file of "name:password"
    imaps_host: str
    imaps_port: int
    ca: Path | None  # None: the trust of the system
    domain: str
    service_url: str
    service_admin: Path  # a file of "name:password"
    mail_host: str  # how the service reaches Stalwart
    imap_port: int
    smtp_port: int
    agent_env: Path | None


@dataclass(frozen=True)
class Copy:
    """One copy, by its name, and the files of its folder."""

    name: str
    folder: Path

    @property
    def source(self) -> Path:
        return self.folder / "source.env"

    @property
    def settings(self) -> Path:
        return self.folder / "clone.env"

    @property
    def made(self) -> Path:
        return self.folder / "made.json"

    @property
    def record(self) -> Path:
        return self.folder / "copied.txt"

    @property
    def listing(self) -> Path:
        return self.folder / "folders.txt"


def load_target(path: Path | None) -> Target:
    """The target ``path`` names, the live setup for what it leaves out, or
    the live setup alone without a file."""
    given = read_env_file(path) if path else {}
    unknown = sorted(set(given) - set(DEFAULTS))
    if unknown:
        sys.exit(f"clone: the target file names unknown keys: {', '.join(unknown)}")
    values = {**DEFAULTS, **given}
    base = path.resolve().parent if path else LIVE

    def at(key: str) -> Path | None:
        return base / values[key] if values[key] else None

    for key in ("SERVICE_URL", "STALWART_URL"):
        url = urlsplit(values[key])
        if url.scheme != "https" and url.hostname not in LOOPBACK:
            sys.exit(
                f"clone: {key} names a host elsewhere over http: the password and"
                " the token would go in plain text, give it https"
            )

    def needed(key: str) -> Path:
        found = at(key)
        if found is None:
            sys.exit(f"clone: the target file leaves {key} empty")
        return found

    return Target(
        folder=needed("CLONE_DIR"),
        stalwart_url=values["STALWART_URL"].rstrip("/"),
        stalwart_admin=needed("STALWART_ADMIN"),
        imaps_host=values["STALWART_IMAPS_HOST"],
        imaps_port=int(values["STALWART_IMAPS_PORT"]),
        ca=at("STALWART_CA"),
        domain=values["DOMAIN"],
        service_url=values["SERVICE_URL"].rstrip("/"),
        service_admin=needed("SERVICE_ADMIN"),
        mail_host=values["SERVICE_MAIL_HOST"],
        imap_port=int(values["SERVICE_IMAP_PORT"]),
        smtp_port=int(values["SERVICE_SMTP_PORT"]),
        agent_env=at("AGENT_ENV"),
    )


def name_and_password(path: Path) -> tuple[str, str]:
    name, _, password = path.read_text("utf-8").strip().partition(":")
    return name, password


def made_of(copy: Copy) -> dict[str, str]:
    """What the script made for ``copy`` so far, empty for nothing."""
    if not copy.made.is_file():
        return {}
    found: dict[str, str] = json.loads(copy.made.read_text("utf-8"))
    return found


def note_made(copy: Copy, **made: str) -> None:
    """Adds ``made`` to what the script made for ``copy``, at once, so a
    run cut off half way leaves --remove what to find."""
    copy.made.write_text(json.dumps({**made_of(copy), **made}), "utf-8")


def stalwart_context(target: Target) -> ssl.SSLContext | None:
    """What a connection to the target's Stalwart trusts: ``STALWART_CA``
    where given, the trust of the system without it."""
    return test_ca_context(target.ca) if target.ca else None


def jmap(target: Target, *calls: list[Any]) -> list[Any]:
    """The answers of Stalwart's JMAP to ``calls``, asked as its
    administrator. A refusal ends the script."""
    user, password = name_and_password(target.stalwart_admin)
    body = json.dumps(
        {
            "using": ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            "methodCalls": list(calls),
        }
    ).encode()
    request = urllib.request.Request(
        f"{target.stalwart_url}/jmap/", body, method="POST"
    )
    basic = base64.b64encode(f"{user}:{password}".encode()).decode()
    request.add_header("Authorization", f"Basic {basic}")
    request.add_header("Content-Type", "application/json")
    context = stalwart_context(target)
    with urllib.request.urlopen(request, timeout=30, context=context) as answer:
        found: list[Any] = json.load(answer)["methodResponses"]
    for name, result, _ in found:
        if name == "error" or result.get("notCreated") or result.get("notDestroyed"):
            sys.exit(f"clone: Stalwart refused {name}: {json.dumps(result)[:400]}")
    return found


def stalwart_accounts(target: Target) -> list[dict[str, Any]]:
    """Every account Stalwart lists."""
    ((_, result, _),) = jmap(target, ["x:Account/get", {"ids": None}, "a"])
    found: list[dict[str, Any]] = result["list"]
    return found


def stalwart_account(target: Target, name: str) -> str | None:
    accounts = stalwart_accounts(target)
    return next((a["id"] for a in accounts if a.get("name") == name), None)


def make_stalwart_account(target: Target, name: str, password: str) -> str:
    """The account ``name`` made in Stalwart, answered with its id."""
    ((_, result, _),) = jmap(target, ["x:Domain/get", {"ids": None}, "d"])
    domain = next((d["id"] for d in result["list"] if d["name"] == target.domain), None)
    if domain is None:
        sys.exit(f"clone: Stalwart has no domain {target.domain}")
    account = {
        "@type": "User",
        "name": name,
        "domainId": domain,
        "description": "a copy of a mailbox for a run of the agents",
        "credentials": {"0": {"@type": "Password", "secret": password}},
        "roles": {"@type": "User"},
        "permissions": {"@type": "Inherit"},
        "quotas": {},
        "aliases": {},
    }
    ((_, made, _),) = jmap(target, ["x:Account/set", {"create": {name: account}}, "a"])
    return str(made["created"][name]["id"])


def open_copy(target: Target, copy: Copy, password: str) -> imaplib.IMAP4_SSL:
    """A connection to the copy's account in Stalwart."""
    context = test_ca_context(target.ca) if target.ca else ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(
        target.imaps_host, target.imaps_port, ssl_context=context, timeout=60
    )
    imap.login(f"{copy.name}@{target.domain}", password)
    return imap


class Admin:
    """The administrator of the target's service, through a token of one
    day made in the UI for one copy and revoked again when it closes."""

    def __init__(self, target: Target, copy: Copy) -> None:
        self.target = target
        # A token of its own per copy: copies made side by side do not
        # revoke each other's.
        self.label = f"clone {copy.name}"

    def __enter__(self) -> SyncMailboxClient:
        name, password = name_and_password(self.target.service_admin)
        url = self.target.service_url
        with httpx.Client(base_url=url, timeout=60, follow_redirects=True) as browser:
            ui_sign_in(browser, name, password)
            token = ui_token(browser, self.label, days=1)
        self.client = SyncMailboxClient(base_url=url, token=token, allow_http=True)
        return self.client

    def __exit__(self, *_: object) -> None:
        me = self.client.get_me()
        for made in self.client.list_tokens(me.user_id):
            if made.name == self.label:
                self.client.revoke_token(me.user_id, made.id)
        self.client.close()


def connect(target: Target, copy: Copy, password: str) -> None:
    """The copy in the target's service, its user and the settings of the
    agents for it. A run cut off half way is taken up: the account and the
    user are made where ``made.json`` lacks them, and a user made before
    gets a new token, as the first was shown once."""
    address = f"{copy.name}@{target.domain}"
    made = made_of(copy)
    with Admin(target, copy) as admin:
        account_id = made.get("account")
        if account_id is None:
            account = admin.create_account(
                "imap",
                address,
                display_name=f"A copy of a mailbox: {copy.name}",
                settings={
                    "host": target.mail_host,
                    "port": target.imap_port,
                    "security": "tls",
                    "smtp_host": target.mail_host,
                    "smtp_port": target.smtp_port,
                    "smtp_security": "tls",
                },
                credentials={"password": password},
            )
            account_id = account.id
            note_made(copy, account=account_id)
        if "user" in made:
            created = admin.create_token(made["user"], "live")
            token = created.secret.get_secret_value()
        else:
            user = made_user(admin, [account_id], RIGHTS, name=copy.name)
            note_made(copy, user=user.user_id)
            token = user.token
    shared = (
        read_env_file(target.agent_env)
        if target.agent_env and target.agent_env.is_file()
        else {}
    )
    lines = [
        "# Made by live/mailbox-agents/clone.py: a copy of real mail.",
        f"MAILBOX_AGENTS_SERVICE_URL={target.service_url}",
        f"MAILBOX_AGENTS_SERVICE_TOKEN={token}",
        f"MAILBOX_AGENTS_ACCOUNTS={account_id}",
        f"MAILBOX_AGENTS_INSTANCE={copy.name}",
        "MAILBOX_AGENTS_STAGE=shadow",
        f"MAILBOX_AGENTS_DATA_DIR={copy.folder / 'data'}",
        *(f"{key}={shared[key]}" for key in SHARED if key in shared),
        "",
    ]
    copy.settings.write_text("\n".join(lines), encoding="utf-8")
    (copy.folder / "data").mkdir(exist_ok=True)


def connected(copy: Copy) -> bool:
    """Whether :func:`connect` finished for ``copy``: its user is made and
    the settings of the agents are written."""
    return "user" in made_of(copy) and copy.settings.exists()


def gone(delete: Any, made_id: str) -> None:
    """``delete`` of ``made_id``, which may be gone already."""
    try:
        delete(made_id)
    except ApiError as exc:
        if exc.status != 404:
            raise


def made_in_stalwart(target: Target, made: dict[str, str], name: str) -> str | None:
    """The id of the account the script made in Stalwart for a copy, None
    where it made none. A copy made before the id was noted has its
    password noted alone, which the script notes only for an account it
    makes, so its account is the one of its name. An account Stalwart no
    longer lists counts as removed: a later --remove, after one cut off,
    or a Stalwart made anew, goes on."""
    if "stalwart" in made:
        noted = made["stalwart"]
        listed = any(a.get("id") == noted for a in stalwart_accounts(target))
        return noted if listed else None
    return stalwart_account(target, name) if "password" in made else None


def remove(target: Target, copy: Copy) -> None:
    """The user and the account of ``copy`` in the service, its account in
    Stalwart where the script made it, and its folder with everything in
    it. The folder of the copies goes too when it is empty then."""
    made = made_of(copy)
    if "account" in made or "user" in made:
        with Admin(target, copy) as admin:
            if "user" in made:
                gone(admin.delete_user, made["user"])
            if "account" in made:
                gone(admin.delete_account, made["account"])
        print("clone: the user and the account deleted in the service")
    found = made_in_stalwart(target, made, copy.name)
    if found:
        jmap(target, ["x:Account/set", {"destroy": [found]}, "a"])
        print("clone: the account deleted in Stalwart")
    if copy.folder.exists():
        shutil.rmtree(copy.folder)
        print(f"clone: the folder of the copy {copy.name} deleted")
    # The folder of the copies goes with the last one: setup.sh of the live
    # setup stops while secrets/clone/ exists.
    if copy.folder.parent.is_dir() and not any(copy.folder.parent.iterdir()):
        copy.folder.parent.rmdir()
