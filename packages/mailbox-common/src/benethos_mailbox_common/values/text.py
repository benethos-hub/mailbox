"""Text as people read it: on one line, and counted in words.

What ends a line to a reader is wider than what ends a line on the wire.
A reader of the log or of a header stops at CR and LF, at the other
control characters and at the line breaks beyond ASCII that
``str.splitlines`` breaks on. A protocol of lines, such as IMAP, POP3 or
SMTP, ends a command at CR, LF and NUL only, and carries every other
character as data.
"""

from __future__ import annotations

import re

# What ends a line to a reader: the controls of C0, DEL and the line
# breaks beyond ASCII, U+2028 among them.
_BREAKS = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")
_RUNS = re.compile(_BREAKS.pattern + "+")
# What a name must not hold: every control character of C0 and C1, which
# a terminal reads as a command, the line and paragraph separators, the
# marks that turn the direction of the text after them, what nobody sees
# (the space and the joiner of no width, the byte order mark, the soft
# hyphen, the tags of U+E0000 to U+E007F, and the invisible marks of
# mathematics, of annotations, of shorthand, of music and of
# hieroglyphs), and a lone
# surrogate, which no encoding can write. The two joiners of an emoji and
# of some scripts, the variation selectors and the format characters a
# reader sees, such as the Arabic number sign, are none of them.
_CONTROLS = re.compile(
    r"[\x00-\x1f\x7f-\x9f\xad\u061c\u200b\u200e\u200f\u202a-\u202e\u2028\u2029"
    r"\u180e\u2060-\u206f\ufeff\ufff9-\ufffb\U00013430-\U0001343f\U0001bca0-\U0001bca3"
    r"\U0001d173-\U0001d17a\U000e0000-\U000e007f\ud800-\udfff]"
)
# What a line of the log must not hold as it is: every control character,
# C1 among them, which a terminal reads as a command, the line and
# paragraph separators, the marks that turn the direction of the text
# after them, and a lone surrogate, which no encoding can write.
_UNSAFE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2028\u2029"
    r"\u2066-\u2069\ud800-\udfff]"
)
# What ends a command or a value of a protocol of lines.
_LINE_ENDS = re.compile(r"[\r\n\x00]")


def escaped(text: str) -> str:
    """``text`` as one line: each break, control character, mark of
    direction and lone surrogate written as its escape, such as a line feed
    as backslash and n. For the log, where a name a caller chose must not
    start a line of its own, move the cursor of a terminal or turn the
    text around."""
    return _UNSAFE.sub(lambda m: m.group().encode("unicode_escape").decode(), text)


def joined(text: str) -> str:
    """``text`` as one line: each run of breaks becomes a space. For a
    header, which must not hold a break, and which a person reads."""
    return _RUNS.sub(" ", text)


def has_control(text: str) -> bool:
    """Whether ``text`` holds a line break, a control character of either
    block, C1 among them, a mark that turns the direction of the text, a
    character nobody sees, such as the space of no width, or a lone
    surrogate. For a name a person reads on one line, and a store writes.
    Letters that look alike, of another script for example, it does not
    tell apart."""
    return control_in(text) is not None


def control_in(text: str) -> str | None:
    """The first character ``has_control`` finds and where it stands, such
    as ``U+00AD at character 4``: a refusal names it, since nobody sees
    it. None without one."""
    found = _CONTROLS.search(text)
    if found is None:
        return None
    return f"U+{ord(found.group()):04X} at character {found.start() + 1}"


def ends_line(*values: str) -> bool:
    """Whether any of ``values`` would end a command of a protocol of
    lines and start one of the caller's choosing."""
    return any(_LINE_ENDS.search(value) for value in values)


def plural(count: int, word: str) -> str:
    """``1 webhook``, ``2 webhooks``."""
    return f"{count} {word}" if count == 1 else f"{count} {word}s"
