"""What every wire protocol's wrapper meets below its library: the server
it connects to, a timeout, TLS that fails, a socket that is not there, a
value beyond ASCII. Translated once, here."""

from __future__ import annotations

import os
import ssl
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any

# Named apart from text() of this module.
from benethos_mailbox_common.values import text as text_values

from ...errors import (
    BadRequestError,
    MailboxServiceError,
    ProviderError,
    ProviderUnavailableError,
)
from .steps import Line

# How a library's exception becomes this project's error: the kinds it
# covers, and what it becomes.
Rule = tuple[
    type[BaseException] | tuple[type[BaseException], ...],
    Callable[[Any], MailboxServiceError],
]

# The address a connection to a host goes to, checked when it is made.
# Raises when the host may not be connected to.
Pick = Callable[[str, int], str]


def text(value: bytes | str) -> str:
    """What a server sent, as text: bytes decoded as UTF-8, anything that
    is not replaced rather than refused."""
    return (
        value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    )


def names(values: Iterable[bytes | str]) -> frozenset[str]:
    """Capabilities a server lists, upper case, to be compared as such."""
    return frozenset(text(value).upper() for value in values)


def refuse_line_ends(*values: str, what: str) -> None:
    """Refuse ``values`` that would end the command they go into and
    start one of the caller's choosing (command injection). IMAP, POP3
    and SMTP quote a value, if at all, but keep CR, LF and NUL. ``what``
    names them in the refusal."""
    if text_values.ends_line(*values):
        raise BadRequestError(f"{what} must not hold a line break")


class _TlsSocket(ssl.SSLSocket):
    """Tells its connection's line before the handshake, which reads what
    the server sends as slowly as it likes."""

    def do_handshake(self, block: bool = False) -> None:
        context = self.context
        if isinstance(context, _NamedContext):
            context.line.opened(self)
        super().do_handshake(block)


class _NamedContext(ssl.SSLContext):
    """Verifies the certificate against one host name, whatever address
    the library connected to and hands on as the name."""

    name: str
    line: Line

    def wrap_socket(self, sock: Any, *args: Any, **kwargs: Any) -> Any:
        kwargs["server_hostname"] = self.name
        return super().wrap_socket(sock, *args, **kwargs)


def system_context() -> ssl.SSLContext:
    """A client context as ``ssl.create_default_context`` makes it: the CAs
    of the system, ``SSL_CERT_FILE`` included, and the default checks. One
    for every HTTP client of the process: each holds the CAs anew, some
    hundred KiB. Nobody changes it."""
    return _system_context(*(os.environ.get(name) for name in _CAS))


# What OpenSSL reads the CAs from in place of the system's.
_CAS = ("SSL_CERT_FILE", "SSL_CERT_DIR")


@lru_cache(maxsize=1)
def _system_context(file: str | None, folder: str | None) -> ssl.SSLContext:
    """Kept for the CAs the environment names, which OpenSSL reads itself."""
    return ssl.create_default_context()


def tls_context(host: str, line: Line | None = None) -> ssl.SSLContext:
    """A client context that checks a certificate as ``system_context``
    does, but that of ``host`` even on a connection to an address.
    ``line`` hears of the socket."""
    context = _NamedContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    # Python sets them in ``create_default_context`` alone: since 3.13 a
    # chain has to follow RFC 5280.
    context.verify_flags = system_context().verify_flags
    context.name = host
    context.line = line or Line()
    context.sslsocket_class = _TlsSocket
    return context


def connect_to(host: str, port: int, pick: Pick | None) -> str:
    """Where a connection to ``host`` goes: the address ``pick`` checked,
    or the name itself without a check."""
    return pick(host, port) if pick is not None else host


@dataclass(frozen=True, slots=True)
class Server:
    """A mail server, as IMAP and SMTP connect to it."""

    host: str
    port: int
    security: str  # "tls" or "starttls"
    # Checks the host at each connection. Without: connect by name.
    pick: Pick | None = field(default=None, compare=False)
    # The connection to it, one for each session (``own_line``).
    line: Line = field(default_factory=Line, compare=False, repr=False)

    def own_line(self) -> Server:
        """The same server for a session of its own."""
        return replace(self, line=Line())

    def endpoint(self) -> tuple[str, ssl.SSLContext]:
        """The address to connect to, checked now, and the TLS context
        that verifies the certificate of the host."""
        address = connect_to(self.host, self.port, self.pick)
        return address, tls_context(self.host, self.line)


def unreadable() -> ProviderError:
    """An answer of the server that cannot be read, never quoted."""
    return ProviderError("the mail server sent an answer that cannot be read")


@contextmanager
def translated(*rules: Rule) -> Iterator[None]:
    """Everything that leaves the block as this project's error. Its own
    pass as they are, a library's become what the first rule that covers
    it makes, and the failures below every library are the transport's."""
    with transport_errors():
        try:
            yield
        except MailboxServiceError:
            raise
        except Exception as exc:
            for kinds, make in rules:
                if isinstance(exc, kinds):
                    raise make(exc) from None
            raise


@contextmanager
def transport_errors() -> Iterator[None]:
    """The failures of the transport as this project's errors. A wrapper
    handles its library's own exceptions inside, this the rest."""
    try:
        yield
    except TimeoutError:
        raise ProviderUnavailableError(
            "the mail server did not answer in time"
        ) from None
    except (ssl.SSLError, ssl.CertificateError) as exc:
        raise ProviderError(f"TLS with the mail server failed: {exc}") from None
    except OSError as exc:
        raise ProviderUnavailableError(
            f"the mail server is not reachable: {exc}"
        ) from None
    except UnicodeDecodeError:
        raise unreadable() from None
    except UnicodeError:
        # The libraries write commands in ASCII. Never the error's text: it
        # quotes the character, which may be part of a secret.
        raise BadRequestError(
            "a value beyond ASCII cannot go to the mail server"
        ) from None
    except (ValueError, LookupError):
        # A library that trips over what the server sent, such as an empty
        # line or a challenge that is no base64.
        raise unreadable() from None
