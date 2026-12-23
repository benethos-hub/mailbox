"""The settings of one agent and how they are read: the class, its
checks, and the TLS context of an own CA. ``settings`` offers them."""

from __future__ import annotations

import re
import ssl
from pathlib import Path
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.settings import files
from benethos_mailbox_common.storage import server_place, server_url
from benethos_mailbox_common.times import zones

from ..errors import ConfigError
from .database import server_of, server_problem
from .folders import DATA_DIR, folders, rebased

# The form a keyword must have, MAILBOX_AGENTS_KEYWORD and an agent's
# default_keyword alike: lower case letters, digits and dashes, as
# agent-invoice. No $, which IMAP registers with meanings such as $Junk, no
# capitals, no control character, and so one IMAP atom.
KEYWORD_FORM = re.compile(r"[a-z0-9][a-z0-9-]*")

PREFIX = "MAILBOX_AGENTS_"

# The form of MAILBOX_AGENTS_INSTANCE: lower case letters, digits and
# dashes, a letter first, at most 40.
INSTANCE_FORM = re.compile(r"[a-z][a-z0-9-]{0,39}")

# The form of MAILBOX_AGENTS_SUMMARIZING_LANGUAGE: the name of a language
# in letters, spaces and dashes, at most 40. It stands in a prompt and in
# the version a decision is stored under.
LANGUAGE_FORM = re.compile(r"[^\W\d_](?:[^\W\d_]| |-){0,39}")

# The most days a backfill goes back, a hundred years: a date typed as a
# number of days is refused where it is given, not where it is counted
# back to before the calendar.
MAX_BACKFILL_DAYS = 36_600

Stage = Literal["shadow", "suggest", "full"]
# The settings that hold a secret, each with a _FILE beside it.
SecretName = Literal["service_token", "gateway_key", "a2a_token", "cockpit_secret"]


class Settings(files.FileSettings):
    """The settings of one process, which runs one agent. A name the
    agents do not know is left alone, as the base has it."""

    model_config = {
        "env_prefix": PREFIX,
        "env_file_encoding": "utf-8",
        "frozen": True,
    }

    # --- upstreams ---------------------------------------------------------
    service_url: str | None = None
    service_token: SecretStr | None = None
    service_token_file: Path | None = None
    # The client refuses http to another machine, since the token would
    # travel unencrypted. Between two containers on one network that is
    # the deployment's decision.
    service_allow_http: bool = False
    gateway_url: str | None = None
    gateway_allow_http: bool = False
    gateway_key: SecretStr | None = None
    gateway_key_file: Path | None = None
    gateway_timeout_seconds: float = Field(default=120.0, gt=0)
    model: str | None = None
    # The alias the gateway resolves to an embedding model, for the
    # recognizer by likeness of categorization. Unset: no embedding call.
    embedding_model: str | None = None
    # The certificates of the authorities https to both upstreams trusts,
    # in place of the roots of certifi, for a service or gateway with a
    # certificate of an own CA. SSL_CERT_FILE is not read.
    ca_file: Path | None = None

    # --- what the agent works on and how far it may go ----------------------
    accounts: files.Names = Field(default_factory=list)
    stage: Stage = "shadow"
    keyword: str | None = None
    # One of several processes of one agent, each with a list of its own,
    # such as categorization for partners and categorization for
    # documents: its own state file, keyword, metrics and log lines
    # (decided 2026-11-25).
    instance: str | None = None

    # --- the loop ------------------------------------------------------------
    poll_seconds: float = Field(default=60.0, gt=0)
    tick_seconds: float = Field(default=900.0, gt=0)
    max_attempts: int = Field(default=5, ge=1)
    backoff_ceiling_seconds: float = Field(default=3600.0, gt=0)
    backfill_days: int = Field(default=7, ge=0, le=MAX_BACKFILL_DAYS)
    # How many due messages of an agent that decides a message alone are
    # decided at once. Their effects stay one at a time, in order. The
    # bound keeps a typing mistake from opening hundreds of connections.
    model_calls_at_once: int = Field(default=1, ge=1, le=16)

    # --- earlier decisions alike, docs/mailbox-agents/concept/runtime.md ----
    # How alike an earlier decision must be, 1 the most: measured for
    # Qwen3-Embedding-4B, to be set anew for another embedding model.
    alike_threshold: float = Field(default=0.85, gt=0, le=1)
    # How many earlier decisions must be that alike, and agree.
    alike_neighbours: int = Field(default=2, ge=1, le=10)
    # The share of the mails decided by earlier ones that the model decides
    # all the same, to check them. 100: the earlier ones are only measured.
    alike_check_percent: int = Field(default=100, ge=0, le=100)
    # The examples kept per space, the newest, and for how many days.
    alike_examples: int = Field(default=5000, ge=1)
    alike_retention_days: int = Field(default=365, ge=1)

    # --- state, metrics, log ---------------------------------------------------
    data_dir: Path = DATA_DIR
    prompt_retention_days: int = Field(default=0, ge=0)
    # The state on a PostgreSQL server, docs/mailbox-agents/concept/state.md:
    # a file of SQLite unless storage is postgres.
    storage: Literal["sqlite", "postgres"] = "sqlite"
    database_url: str | None = None
    database_password_file: Path | None = None
    database_tls: Literal["verify", "off"] = "verify"
    database_ca_file: Path | None = None
    database_readers: files.Names = Field(default_factory=list)
    metrics_port: int = Field(default=0, ge=0, le=65535)
    # Spans over OTLP and HTTP, docs/mailbox-agents/concept/operation.md:
    # off unless an endpoint is set.
    otlp_endpoint: str | None = None
    otlp_headers_file: Path | None = None
    otlp_allow_http: bool = False
    # The entrance for peers over A2A, docs/mailbox-agents/concept/a2a.md:
    # off unless a port is set, and then only with a token.
    a2a_port: int = Field(default=0, ge=0, le=65535)
    a2a_host: str = "127.0.0.1"
    a2a_url: str | None = None
    a2a_token: SecretStr | None = None
    a2a_token_file: Path | None = None
    # Whether a peer is told the fields of a decision. Off by default: a
    # field may hold a value taken from the mail.
    a2a_fields: bool = False
    # The cockpit, docs/mailbox-agents/concept/cockpit.md: started by hand,
    # and only with its secret.
    cockpit_host: str = "127.0.0.1"
    cockpit_port: int = Field(default=9480, ge=0, le=65535)
    cockpit_secret: SecretStr | None = None
    cockpit_secret_file: Path | None = None
    # The servers whose states the cockpit reads, as
    # postgresql://<role>@<host>:<port>/<database>: its role and the
    # database it signs in to first. One password for them, in a file.
    cockpit_database_urls: files.Names = Field(default_factory=list)
    cockpit_database_password_file: Path | None = None
    # The time zone of the owner, as an IANA name such as Europe/Berlin: a
    # day of the cockpit starts at midnight there. UTC when unset.
    cockpit_time_zone: str = "UTC"
    # The address of the mailbox service as the owner's browser reaches it,
    # such as https://mailbox.example.org. The page of a message links to
    # the mail there. No link when it is unset.
    cockpit_service_ui_url: str | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- awaiting_reply, docs/mailbox-agents/concept/agent-awaiting-reply.md ----------
    reply_days: int = Field(default=3, ge=1)

    # --- inquiries, docs/mailbox-agents/concept/agent-inquiries.md --------------------
    inquiries_patterns_file: Path | None = None

    # --- categorization, docs/mailbox-agents/concept/agent-categorization.md
    categorization_file: Path | None = None

    # --- filing, docs/mailbox-agents/concept/agent-filing.md -----------------
    filing_file: Path | None = None

    # --- forwarding, docs/mailbox-agents/concept/agent-forwarding.md ---------
    forwarding_file: Path | None = None

    # --- handover, docs/mailbox-agents/concept/agent-handover.md -------------
    handover_file: Path | None = None

    # --- summarizing, docs/mailbox-agents/concept/agent-summarizing.md -------
    summarizing_form: Literal["card", "quotes", "text"] = "card"
    summarizing_unit: Literal["message", "thread"] = "message"
    summarizing_language: str | None = None
    summarizing_min_characters: int = Field(default=600, ge=0)
    summarizing_keywords: files.Names = Field(default_factory=list)

    @field_validator(
        "ca_file",
        "keyword",
        "instance",
        "categorization_file",
        "filing_file",
        "forwarding_file",
        "handover_file",
        "inquiries_patterns_file",
        "summarizing_language",
        "otlp_endpoint",
        "otlp_headers_file",
        "service_token_file",
        "gateway_key_file",
        "a2a_url",
        "a2a_token_file",
        "cockpit_secret_file",
        "database_url",
        "database_password_file",
        "database_ca_file",
        "cockpit_database_password_file",
        "embedding_model",
        "cockpit_service_ui_url",
        mode="before",
    )
    @classmethod
    def _empty_is_unset(cls, value: Any) -> Any:
        """An empty line, as ``.env.example`` holds, is not set: a path
        would be the folder ``.``, a keyword one that is refused."""
        return None if value == "" else value

    @field_validator("ca_file")
    @classmethod
    def _readable_ca(cls, value: Path | None) -> Path | None:
        """Read at the start: a missing file, or one without a certificate,
        stops it, not the first call."""
        if value is not None:
            _context(value)
        return value

    @field_validator("cockpit_time_zone", mode="before")
    @classmethod
    def _zone_or_utc(cls, value: Any) -> Any:
        """An empty line, as ``.env.example`` holds, is UTC."""
        return "UTC" if value == "" else value

    @field_validator("cockpit_time_zone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        """A name the zone data knows, read at the start: an unknown one
        stops it, not the first page."""
        zones.zone_named(value)
        return value

    @field_validator("cockpit_service_ui_url")
    @classmethod
    def _browser_address(cls, value: str | None) -> str | None:
        """An address with http or https and a host, without a query, a
        fragment or a name and password, read at the start. A slash at its
        end is taken off, as the cockpit adds the path of a page."""
        if value is None:
            return None
        parts = urlsplit(value)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or any(mark in value for mark in "?#")
            or "@" in parts.netloc
        ):
            raise ValueError(
                "the mailbox service for the browser is an address such as "
                "https://mailbox.example.org, without a query or a fragment"
            )
        return value.rstrip("/")

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: Any) -> Any:
        return value.upper() if isinstance(value, str) else value

    @field_validator("keyword")
    @classmethod
    def _one_word(cls, value: str | None) -> str | None:
        """A keyword is lower case letters, digits and dashes, as the
        agents' own: one IMAP atom without a meaning of its own."""
        if value is not None and not KEYWORD_FORM.fullmatch(value):
            raise ValueError(
                "a keyword is lower case letters, digits and dashes, "
                "such as agent-invoice"
            )
        return value

    @field_validator("instance")
    @classmethod
    def _instance(cls, value: str | None) -> str | None:
        """Lower case letters, digits and dashes, a letter first: it stands
        in the name of a file and of a keyword."""
        if value is not None and not INSTANCE_FORM.fullmatch(value):
            raise ValueError(
                "an instance is lower case letters, digits and dashes, a letter "
                "first, such as partner"
            )
        return value

    @field_validator("summarizing_language")
    @classmethod
    def _language(cls, value: str | None) -> str | None:
        """The name of a language, as German or English."""
        if value is not None and not LANGUAGE_FORM.fullmatch(value):
            raise ValueError(
                "a language is named in letters, spaces and dashes, at most "
                "40, such as German"
            )
        return value

    @field_validator("summarizing_keywords")
    @classmethod
    def _patterns(cls, value: list[str]) -> list[str]:
        """Keywords as a list's ``on`` names them, a ``*`` at the end for
        every keyword a pattern starts."""
        for pattern in value:
            if not KEYWORD_FORM.fullmatch(pattern.removesuffix("*")):
                raise ValueError(
                    "a keyword is lower case letters, digits and dashes, "
                    "a * at its end for every keyword it starts"
                )
        return value

    @model_validator(mode="after")
    def _secrets_from_files(self) -> Settings:
        """Read a secret named by its ``_FILE`` setting, and register both
        secrets so no error text carries them. An empty value counts as not
        set, as the empty line ``.env.example`` holds. A file may start
        with the mark of UTF-8 an editor puts there. A secret is printable
        ASCII, as a header of HTTP carries it: any other is refused by the
        name of its setting, never with its value."""
        for name in get_args(SecretName):
            setting = f"{PREFIX}{name.upper()}"
            given: SecretStr | None = getattr(self, name)
            if given is not None and not given.get_secret_value():
                object.__setattr__(self, name, None)
            path: Path | None = getattr(self, f"{name}_file")
            if getattr(self, name) is None and path is not None:
                setting += "_FILE"
                try:
                    text = files.secret_file(path)
                except (OSError, ValueError) as exc:
                    raise ValueError(
                        f"{setting} cannot be read ({type(exc).__name__})"
                    ) from None
                object.__setattr__(self, name, SecretStr(text) if text else None)
            secret: SecretStr | None = getattr(self, name)
            if secret is not None:
                value = secret.get_secret_value()
                if not (value.isascii() and value.isprintable()):
                    raise ValueError(
                        f"{setting} holds a character that is not printable ASCII"
                    )
                redact.note(value)
        return self

    @model_validator(mode="after")
    def _on_a_server(self) -> Settings:
        """The rules of a state on a PostgreSQL server."""
        problem = server_problem(
            storage=self.storage,
            url=self.database_url,
            password_file=self.database_password_file,
            readers=self.database_readers,
            retention_days=self.prompt_retention_days,
        )
        if problem is not None:
            raise ValueError(problem)
        for url in self.cockpit_database_urls:
            problem = server_url.url_problem(url, "cockpit_database_urls")
            if problem is not None:
                raise ValueError(problem)
        if self.cockpit_database_urls and self.cockpit_database_password_file is None:
            raise ValueError(
                "cockpit_database_urls needs cockpit_database_password_file"
            )
        return self

    def cockpit_servers(self) -> list[server_place.Server]:
        """The servers the cockpit reads, the password of its role read
        now. TLS as ``DATABASE_TLS`` and ``DATABASE_CA_FILE`` say."""
        return [
            server_of(
                url,
                self.cockpit_database_password_file,
                tls=self.database_tls,
                ca_file=self.database_ca_file,
                setting=f"{PREFIX}COCKPIT_DATABASE_PASSWORD_FILE",
            )
            for url in self.cockpit_database_urls
        ]

    def database_server(self) -> server_place.Server:
        """The server of a state on PostgreSQL, the password of its role
        read now."""
        return server_of(
            self.database_url,
            self.database_password_file,
            tls=self.database_tls,
            ca_file=self.database_ca_file,
            setting=f"{PREFIX}DATABASE_PASSWORD_FILE",
        )

    def missing(self, names: tuple[str, ...]) -> list[str]:
        """The settings among ``names`` that are not set, as their full
        environment names."""
        return [f"{PREFIX}{name.upper()}" for name in names if not getattr(self, name)]

    def ssl_context(self) -> ssl.SSLContext | None:
        """The TLS context for both upstreams when ``CA_FILE`` names one,
        trusting the authorities of that file only. None keeps the roots
        of certifi."""
        return None if self.ca_file is None else _context(self.ca_file)

    def secret(
        self,
        name: SecretName,
    ) -> str:
        """The value of a secret, or a :class:`ConfigError` naming it."""
        found: SecretStr | None = getattr(self, name)
        if found is None:
            raise ConfigError(f"{PREFIX}{name.upper()} is not set")
        return found.get_secret_value()


def _context(path: Path) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cafile=str(path))
    except (OSError, ssl.SSLError):
        raise ValueError("a readable file of PEM certificates") from None


def load_settings(env_file: Path | None = None, **overrides: Any) -> Settings:
    """The settings from the environment and the settings file of
    :func:`~.folders.folders`, read when it exists. A file named on
    purpose must exist. Outside the layout of the repository a relative
    path counts from the folder of the settings file, and the state
    files go into the data folder that comes with it.

    A wrong setting becomes a :class:`ConfigError` that names the setting
    and the rule, never the value, which may be a secret.
    """
    where = folders(env_file)
    if where.origin == "named" and not where.env_file.is_file():
        raise ConfigError(f"the settings file {where.env_file.name} does not exist")
    try:
        return files.load(Settings, where.env_file, **rebased(where, overrides))
    except ValidationError as exc:
        problems = ", ".join(files.problems(Settings, exc))
        raise ConfigError(f"wrong settings: {problems}") from None
    except ValueError as exc:
        # A file that is not UTF-8: its message names the file alone.
        raise ConfigError(str(exc)) from None
