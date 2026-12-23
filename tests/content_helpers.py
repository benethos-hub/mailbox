"""What never belongs in a versioned file, as rules for one line, and
lines that show each rule.

``test_repo_content.py`` holds every tracked file to the rules, and
``test_pre_commit.py`` holds the hook in ``.githooks/`` to the same
lines of credentials and addresses, so the two cannot drift apart.
The rules follow the patterns of ``.githooks/pre-commit``, written there
for grep. A change to one changes the other.

The lines are put together here, so this file holds none of them."""

from __future__ import annotations

import re

ALLOW = "pragma: allowlist secret"
# What a line ends with that must hold a character nobody sees.
ALLOW_UNSEEN = "pragma: allowlist unseen"

# Files of a third party, kept as their package publishes them, licence
# notices untouched (2026-12-04). The notices of the libraries inside the
# bundle of Swagger UI name an author's address, and the bundle holds a
# zero-width space in its code. .githooks/pre-commit names NOTICES as
# well.
_SWAGGER = (
    "packages/mailbox-service/src/benethos_mailbox_service/web/pages/docs"
    "/vendor/swagger-ui/"
)
NOTICES = frozenset({f"{_SWAGGER}swagger-ui-bundle.js.LICENSE.txt"})
UNSEEN_KEPT = frozenset({f"{_SWAGGER}swagger-ui-bundle.js"})

# A user's folder on Windows, macOS and Linux, a drive as WSL and Git Bash
# mount it, and any drive path but the programs' folders, which a script
# may name on purpose. A letter after a backslash is a regular expression,
# as \d:\d, and one after a dot the end of a name, as caddy.d:/etc.
PATH = re.compile(
    r"[A-Za-z]:[\\/]+Users[\\/]|(?<![\w.])/Users/\w|(?<![\w.])/home/\w"
    r"|(?<![\w.])/mnt/[a-z]/"
    # The home of root, and a path into WSL from Windows.
    r"|(?<![\w.])/root/[\w.]|\\wsl(?:\.localhost|\$)\\"
    r"|(?<![\w.])/[A-Za-z]/(?:Users|home|projects)/\w"
    r"|(?<![\w\\.])[A-Za-z]:[\\/]+(?!Program Files|Windows\b)[A-Za-z0-9_]"
)
# An id as the service makes it: three letters, an underscore and 64 hex
# digits. Documents and tests write short ones, such as acc_1.
SERVICE_ID = re.compile(r"\b[a-z]{3}_[0-9a-f]{32,}")
CREDENTIAL = re.compile(
    # A token of the service and a signing secret of a webhook.
    r"mbx_[A-Za-z0-9_-]{16,}|whsec_[A-Za-z0-9_-]{16,}"
    # A key of a model provider, as the agents' gateway takes one, a
    # GitLab token and an AWS access key.
    r"|sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{20,}"
    r"|glpat-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}"
    # A token of PyPI, which begins with the name of its server.
    r"|pypi-AgE[A-Za-z0-9_-]{16,}"
    # A Google client secret, access token and refresh token, and a
    # Microsoft client secret.
    r"|GOCSPX-[A-Za-z0-9_-]{16,}|ya29\.[A-Za-z0-9_-]{20,}|1//0[A-Za-z0-9_-]{30,}"
    r"|[A-Za-z0-9_~.-]{3}[0-9]Q~[A-Za-z0-9_~.-]{30,}"
    r"|Bearer [A-Za-z0-9._-]{16,}|gh[pousr]_[A-Za-z0-9]{16,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    # A token or a code of the authorization server of the connected apps.
    r"|ory_(?:at|rt|ac)_[A-Za-z0-9_-]{20,}"
    # A cookie of the configuration UI and of the agents' cockpit: a
    # session, a sign-in under way.
    r"|mailbox_(?:ui_(?:session|login|pending)|cockpit_(?:session|login))"
    r"=[A-Za-z0-9_-]{16,}"
    r"|BEGIN (?:RSA |OPENSSH |EC |DSA |PGP |ENCRYPTED )?PRIVATE KEY"
    # The recovery key keys init prints, a basic authorization, the secret
    # of a second factor as an otpauth link, and a URL with a password.
    r"|(?:[A-Z2-7]{4}-){12}[A-Z2-7]{4}"
    r"|Basic [A-Za-z0-9+/=]{16,}"
    r"|otpauth://[a-z]+/[^\s\"']*secret=[A-Z2-7]{16,}"
    r"|[a-z][a-z0-9+.-]*://[^\s/:@\"']*:[^\s/@\"']{8,}@"
    # A JSON web token, three parts of base64 with dots between, a token
    # given to an API in another scheme, and the user of curl.
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|Authorization: (?:Token|ApiKey) [A-Za-z0-9._-]{8,}"
    r"|curl .*-u [\"']?[^\s:$\"'<>]+:[^\s$\"'<>]{8,}"
    # A name that ends in TOKEN, SECRET, PASSWORD or _KEY, maybe with more
    # parts such as _ENV, then the value. _KEYWORD is no such name. A
    # value that starts with / is a path.
    r"|(?:TOKEN|SECRET|PASSWORD|_KEY)(?:_[A-Z]+)*\s*[:=]\s*[\"']?"
    r"[A-Za-z0-9+_-][A-Za-z0-9+/_.-]{11,}"
    # An app password of Google in the four groups its page shows, behind
    # a name that ends in PASSWORD: words of a sentence look alike.
    r"|PASSWORD(?:_[A-Z]+)*\s*[:=]\s*[\"']?(?:[a-z]{4} ){3}[a-z]{4}(?:[^a-z]|$)"
)
# The same in any case, as JSON and YAML write it: a quoted value, or a
# bare one that ends the line or a word. A bare value with a dot or a
# bracket is code, such as token = base64.b64encode(raw).
NAMED = re.compile(
    r"(?:^|[^a-z0-9])[\"']?[a-z0-9_]*(?:token|secret|password|passwd|_key)[\"']?"
    r"\s*[:=]\s*"
    r"(?:[\"'][A-Za-z0-9+_-][A-Za-z0-9+/_.-]{11,}"
    r"|[A-Za-z0-9+_-][A-Za-z0-9+/_-]{11,}(?:\s|$))",
    re.IGNORECASE,
)
# A shorter value, or one with other characters such as a password holds:
# a value in quotes, given to more names, also behind the type of a
# variable or an index, a bare one behind an environment variable or an
# option of a command, and one YAML ends a line with, maybe before a
# comment. MIXED holds each to a digit and a letter, which a word of the
# code seldom has both of.
_VALUE = r"[^\s\"'\\{}$<>]{8,}"
_BARE = r"[^\s\"'\\{}$<>()\[\],;`]{8,}"
WIDE_NAMED = re.compile(
    r"(?:token|secret|password|passwd|passphrase|pwd|api-?key|[_-]key|_pass)"
    r"[\"']?\]?(?:\s*:\s*[a-z][a-z0-9_.| \[\]]*)?\s*[:=]\s*"
    rf"[\"']{_VALUE}[\"']"
    rf"|--[a-z-]*(?:token|secret|password|passphrase|api-?key)[ =][\"']?{_BARE}"
    r"|(?:token|secret|password|passwd|passphrase|pwd|api-?key|[_-]key|_pass)"
    rf":\s+{_BARE}\s*(?:\s#.*)?$",
    re.IGNORECASE,
)
WIDE_ENV = re.compile(
    r"(?:TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|PWD|_KEY|_PASS)"
    rf"(?:[\"']\s*,\s*[\"']{_VALUE}[\"']|={_BARE}(?:\s|$))"
    # Two names of the containers here that say nothing of what they hold.
    rf"|(?:STALWART_RECOVERY_ADMIN|SECRETS_SYSTEM)[\"']?\s*[:=]\s*[\"']?{_BARE}"
)
# A key that names something and opens nothing: that of a send, of a
# cache, of an order. It is read without the word.
KEY_OF_NOTHING = re.compile(
    r"(idempotency|Idempotency|IDEMPOTENCY|cache|Cache|CACHE|sort|Sort|SORT)"
    r"[_-](?:[Kk]ey|KEY)"
)
_COMMENT = re.compile(r"\s+#.*$")
# What such a name is given in code without being a value: the path of a
# *_FILE setting, a constant or the name of an environment variable, the
# name of a field in quotes, a type, an attribute and the folder a shell
# works in.
REFERENCE = re.compile(
    r"_FILE[\"']?\s*[:=]"
    r"|^PWD=/"
    r"|[:=]\s*[\"']?[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$"
    r"|[:=]\s*[\"'][a-z]+(?:_[a-z]+)+$"
    r"|[:=]\s*[A-Z][a-z]+(?:[A-Z][a-z]+)+$"
    r"|[:=]\s*[a-z_]+(?:\.[a-z_]+)+$"
)


# Domains reserved for examples and tests (RFC 2606, RFC 6761), each
# with its subdomains, and the addresses a commit trailer names on
# purpose.
RESERVED_SUFFIXES = (".example", ".test", ".invalid", ".localhost")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net")
ALLOWED_ADDRESSES = frozenset({"noreply@anthropic.com"})
# The domain of GitHub's private commit addresses, as a whole.
NOREPLY_DOMAIN = "users.noreply.github.com"
# Something before the @, so a decorator such as @pytest.fixture is no
# address, and * for a sender pattern such as *@*.example. A domain may
# hold letters beyond ASCII, and its last label is letters alone, so
# actions/checkout@v7.0.1 is no address. A label ends at & and #, so an
# escaped &gt; is not part of it. LABEL and LAST hold the characters of
# label and last in the hook.
LABEL = r"[^][\s@<>(){}\"'`,;:/\\!?=|.&#]"
LAST = r"[^][\s\d@<>(){}\"'`,;:/\\!?=|._*+%&#-]"
ADDRESS = re.compile(
    rf"(?<![A-Za-z0-9._%+*-])([A-Za-z0-9._%+*-]+)@((?:{LABEL}+\.)+{LAST}{LAST}+)"
)


def _reserved(domain: str) -> bool:
    """Whether ``domain`` is reserved for examples, or names no domain of
    anyone: a placeholder such as ``*.domain`` or a whole top-level
    domain such as ``*.de``, one label after the wildcards."""
    domain = domain.lower()
    labels = [label for label in domain.split(".") if label != "*"]
    return (
        len(labels) < 2
        or domain.endswith(RESERVED_SUFFIXES)
        or any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS)
    )


def addresses(line: str) -> list[str]:
    """The addresses and sender patterns of ``line`` on a domain that is
    not reserved for examples."""
    return [
        found.group(0)
        for found in ADDRESS.finditer(line)
        if not _reserved(found.group(2))
        and found.group(0).lower() not in ALLOWED_ADDRESSES
        and found.group(2).lower() != NOREPLY_DOMAIN
    ]


def _mixed(found: str) -> bool:
    """Whether the value at the end of ``found`` holds a digit and a
    letter: in quotes what is between the last two, else what follows the
    name and its = or blank."""
    if found[-1] in "\"'":
        value = re.split(r"[\"']", found[:-1])[-1]
    else:
        value = re.sub(r"^[^=\s]*[=\s]+", "", found)
    return bool(re.search(r"[0-9]", value) and re.search(r"[A-Za-z]", value))


def credentials(line: str) -> list[str]:
    """What in ``line`` looks like a credential, each cut to its start."""
    line = KEY_OF_NOTHING.sub(r"\1", line)
    found = [m.group(0).rstrip() for m in CREDENTIAL.finditer(line)]
    found += [m.group(0).rstrip() for m in NAMED.finditer(line)]
    wide = [*WIDE_NAMED.finditer(line), *WIDE_ENV.finditer(line)]
    parts = [_COMMENT.sub("", m.group(0)).rstrip() for m in wide]
    found += [text for text in parts if _mixed(text)]
    starts = [text[:12] for text in found if not REFERENCE.search(text)]
    return list(dict.fromkeys(starts))


# What a reader cannot see and an editor may drop or reorder without a
# visible change: the soft hyphen, the marks of direction, the
# zero-width characters, the separators of lines and paragraphs, the word
# joiner and its kin, and the byte order mark, also at the start of a
# file. A source names them as escapes.
UNSEEN = re.compile(
    "[\u00ad\u061c\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u2069\ufeff]"
)


def unseen(line: str) -> list[str]:
    """The characters in ``line`` nobody sees, each as its code point."""
    if ALLOW_UNSEEN in line:
        return []
    return [f"U+{ord(found.group(0)):04X}" for found in UNSEEN.finditer(line)]


def problems(line: str) -> list[str]:
    """What is wrong with one line, each named by its rule."""
    if ALLOW in line:
        return []
    found = [f"path {m.group(0)}" for m in PATH.finditer(line)]
    found += [f"service id {m.group(0)[:8]}..." for m in SERVICE_ID.finditer(line)]
    found += [f"credential {start}..." for start in credentials(line)]
    found += [f"address {address}" for address in addresses(line)]
    return found


# -- lines for both tests, split so no file of the repository holds one.

_RANDOM = "Zq7xW2pL9mN4vB8k"

# A credential, in the forms the rules know.
CREDENTIALS = {
    "service-token": "token = " + "mbx" + "_" + "A1b2C3d4E5f6G7h8I9",
    "json-token": '{"token": "' + "mbx" + "_" + 'abcdefghijklmnop1234"}',
    "webhook-secret": "secret " + "whsec" + "_" + "A1b2C3d4E5f6G7h8I9",
    "google-client-secret": "GOCSPX" + "-" + "A1b2C3d4E5f6G7h8I9j0",
    "google-access-token": "ya29" + "." + "a0AfH6SMBxA1b2C3d4E5f6G7h8",
    "google-refresh-token": "1/" + "/0" + "gA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6",
    "microsoft-client-secret": "abc8" + "Q~" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7",
    "bearer": "Authorization: " + "Bearer " + "abcdefghijklmnop1234",
    "github-token": "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0",
    "anthropic-key": "key " + "sk" + "-ant-" + "api03-A1b2C3d4E5f6G7h8I9",
    "model-key": "key " + "sk" + "-" + "proj-A1b2C3d4E5f6G7h8I9j0",
    "gitlab-token": "glpat" + "-" + "A1b2C3d4E5f6G7h8I9j0",
    "aws-key": "AKIA" + "ABCDEFGHIJKLMNOP",
    "private-key": "-----" + "BEGIN " + "OPENSSH PRIVATE KEY-----",
    "pkcs8-key": "-----" + "BEGIN " + "ENCRYPTED PRIVATE KEY-----",
    "env-bare": "MAILBOX_SERVICE_TOKEN" + "=" + _RANDOM,
    "env-spaced-quoted": "LIVE_IMAP_PASSWORD = " + '"' + _RANDOM + '"',
    "env-app-password": "LIVE_IMAP_PASSWORD" + "=" + "abcdefghijklmnop",
    "env-app-password-groups": "LIVE_GMAIL_APP_PASSWORD"
    + '="'
    + 'abcd efgh ijkl mnop"',
    "env-app-password-groups-bare": "LIVE_PASSWORD" + "=" + "abcd efgh ijkl mnop",
    "hydra-token": "the answer held " + "ory" + "_at_" + _RANDOM * 2,
    "client-secret": "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET" + "=" + _RANDOM,
    "master-key": "MAILBOX_SERVICE_KEY" + ": " + _RANDOM + "x9",
    "yaml-quoted": "SERVICE_TOKEN: " + "'" + "abcdefghijklmnop1234" + "'",
    "json-lower-case": '{"password": "' + 'Tr0ub4dor3xyzabc"}',
    "yaml-lower-case": "token: " + "abcdefghijklmnopq",
    "mixed-case": "Master_Key = " + "abcdefghijklmnopq",
    "python-literal": "password = " + '"' + "hunter2-but-longer" + '"',
    "recovery-key": "-".join(["AB2C"] * 13),
    "basic": "Authorization: " + "Basic " + "YWRtaW46c2VjcmV0cGFzcw==",
    "otpauth": "otpauth://totp/Mailbox:admin?"
    + "secret="
    + "JBSWY3DPEHPK3PXP"
    + "&issuer=x",
    "url-password": "https://" + "admin:" + "Tr0ub4dor3x" + "@" + "host.example/",
    "ui-cookie": "Cookie: " + "mailbox_ui_" + "session=" + "A1b2C3d4E5f6G7h8I9j0K1",
    "cockpit-cookie": "-H 'Cookie: mailbox_cockpit_" + "session=" + _RANDOM + "'",
    "special-quoted": "password = " + '"' + "Tr0ub&dor#3" + '"',
    "special-env": "LIVE_IMAP_PASSWORD" + "=" + "Tr0ub&dor#3",
    "short-json": '{"password": "' + 'hunter22"}',
    "typed": "password: str = " + '"' + "Tr0ub4dor" + '"',
    "typed-constant": "API_PASSWORD: Final[str] = " + '"' + "Tr0ub4dor" + '"',
    "environ": 'os.environ["LIVE_PASSWORD"] = ' + '"' + "Tr0ub4dor" + '"',
    "setenv": 'monkeypatch.setenv("LIVE_PASSWORD", ' + '"' + "Tr0ub4dor" + '")',
    "option": "login --password " + "Tr0ub4dor",
    "curl": "curl -u admin:" + "Tr0ub4dor" + " https://host.example/",
    "api-key": 'apikey = "' + 'a1b2c3d4e5"',
    "header-key": '"X-Api-Key": "' + 'a1b2c3d4e5"',
    "pwd": "pwd: " + "Tr0ub4dor",
    "passphrase": 'passphrase = "' + 'c0rrect-horse"',
    "pass": "SMTP_PASS" + "=" + "Tr0ub4dor",
    "other-scheme": "Authorization: " + "Token " + "a1b2c3d4e5f6",
    "url-no-user": "redis://" + ":" + "Tr0ub4dor3x" + "@" + "host.example/0",
    "yaml-comment": "password: " + "Tr0ub4dor" + "  # the one of admin",
    "pypi-token": "twine upload -p " + "pypi" + "-AgE" + "IcHlwaS5vcmcCJDk4",
    "recovery-admin": "STALWART_RECOVERY_ADMIN" + "=" + "admin:" + "Tr0ub4dor",
    "system-secret": "SECRETS_SYSTEM" + "=" + "3f9a0b1c" * 4,
    "system-secret-yaml": "      SECRETS_SYSTEM" + ": " + "3f9a0b1c" * 4,
    "jwt": "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiIxIn0" + "." + _RANDOM,
}

# A path of a machine or of a user.
PATHS = [
    "C:" + "\\Users\\someone\\project",
    "D:/" + "Users/someone/x",
    "/" + "Users/someone/project",
    "/" + "home/someone/.local",
    "sh /" + "mnt/d/projects/x/setup.sh",
    "/" + "c/Users/someone/project",
    "cd /" + "d/projects/mailbox",
    "D:" + "\\projects\\mailbox\\data",
    "d:" + "/projects/mailbox",
    "/" + "root/.ssh/id_ed25519",
    "\\\\" + "wsl.localhost\\Ubuntu\\home\\someone",
    "\\\\" + "wsl$\\Ubuntu\\srv",
]
# A path inside the project, a program's folder, and what only looks like
# a path.
PROJECT_PATHS = [
    "containers/production/mailbox-service/secrets/master.key",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "      - ./caddy.d:/etc/caddy/caddy.d:ro",
    r"re.compile(r'\d:\d')",
    # Read alike by the hook, whatever the letters of its shell.
    "D:" + "\\Ärger\\x",
    "see https://example.org/home/page",
]
# An id as the service gives it to a real record, and short ones.
IDS = [
    "account " + "acc" + "_" + "3f9a" * 16,
    "token " + "tok" + "_" + "0b1c" * 16,
    "with letters behind it " + "acc" + "_" + "3f9a" * 16 + "xyz",
]
SHORT_IDS = "account acc_1, message m1, the commit 3f9a0b1c"

# A name that is given something else than a value.
REFERENCES = [
    "MAILBOX_SERVICE_KEY_FILE=/run/secrets/master_key",
    "MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET_FILE=config/google_client_secret",
    "MAILBOX_SERVICE_TOKEN: ${MAILBOX_SERVICE_TOKEN}",
    "MIN_PASSWORD: each name must begin with a letter",
    'headers={"Authorization": f"Bearer {token}"}',
    "token = base64.b64encode(raw).decode()",
    "tokens_in=calls.tokens_in",
    'ADD_KEYWORD = "add_keyword_long_value"',
    'TOKEN_ENV = "MAILBOX_SERVICE_TOKEN"',
    "    MIN_PASSWORD=MIN_PASSWORD,",
    "secret = SECRET_PREFIX + secret_values.token()",
    '    APP_PASSWORD = "app_password"',
    'REFRESH_TOKEN = "refresh_token"',
    "credentials = {REFRESH_TOKEN: tokens.refresh_token}",
    "    idempotency_key: IdempotencyKey = None,",
    "password: str | None = None",
    'token = os.environ.get("MAILBOX_SERVICE_TOKEN")',
    "a token mbx_…a1 and a secret whsec_new",
    'await client.send_message(account, message, idempotency_key="order-2026-12")',
    '"Idempotency-Key": "order-2026-12-22"',
    "IDEMPOTENCY_KEY=order-2026-12-22",
    'sort_key = "created_at2"',
    'cache_key = "user:1234:profile"',
    "    cache-key: uv-3.15-linux",
    "PWD=/srv/app2/data",
    "    password: changeme  # step 2 of 3",
    "STALWART_RECOVERY_ADMIN=admin:$ADMIN_PASSWORD",
    "      SECRETS_SYSTEM: ${SECRETS_SYSTEM_2}",
]

AT = "@"

# An address or a sender pattern on a domain of someone.
ADDRESSES = {
    "address": "mail to max" + AT + "gmail.com",
    "sender-pattern": 'recipients=["*' + AT + 'firma.de"]',
    "beyond-ascii": "info" + AT + "bücher.de",
    "punycode": "info" + AT + "xn--bcher-kva.de",
    "near-example": "bob" + AT + "example.org.evil",
    "underscore": "admin" + AT + "my_server.local",
    "then-a-digit": "mail to max" + AT + "gmail.com2",
}

# An address on a domain reserved for examples, and what only looks like
# one.
EXAMPLE_ADDRESSES = [
    "a" + AT + "example.com and b" + AT + "mail.example.org",
    'recipients=["*' + AT + '*.firma.example"]',
    "info" + AT + "bücher.example and x" + AT + "host.test",
    "me" + AT + "localhost and *" + AT + "*.de",
    "Co-Authored-By: Claude <noreply" + AT + "anthropic.com>",
    "1+someone" + AT + "users.noreply.github.com",
    "Alice &lt;alice" + AT + "example.com&gt;",
    "uses: actions/checkout" + AT + "v7.0.1",
    "    " + AT + "pytest.fixture",
    AT + 'pytest.mark.parametrize("line", LINES)',
    "uvx uv" + AT + "0.13.9 lock --check",
]
