"""Make the shipped images from the sources in ``brand/``.

``uv run python assets/build.py`` writes them anew, ``--check`` only
names the ones that differ from what it would write. The sources stay
as they came, with their C2PA manifest. What is made from them goes
without it:

- the icon of the configuration UI, its sidebar and favicon, from the
  3D icon.
- the logo above the sign-in card, from the 3D logo, and for dark
  mode the same with a light word mark.
- ``brand/social-preview.png``, the image GitHub shows when the
  repository is linked: the 3D logo, who works with the service, the
  mail accounts it reaches and its licence, the 3D icon faint behind.
  ``--social`` renders it with a Chromium browser (Chrome, Edge or
  Chromium), which ``--check`` cannot repeat byte for byte. It goes up
  by hand, under Settings, General, Social preview.
- ``brand/icon.png``, the 3D icon at 512 by 512 on no background, for
  the MCP Registry and the Claude Desktop bundle, and the same at 64 by
  64 in the MCP package, which the server names in its server info.
  ``--icon`` renders both the same way.
- ``architecture/architecture.png`` and ``architecture-dark.png``, the
  diagram of the repository's README, from
  ``architecture/architecture.html``, and the same three files in
  ``mailbox-service/``, ``mailbox-client/`` and ``mailbox-mcp/`` for the
  README of each, and in ``demo/`` in a folder per demo, named as the
  demo's under ``containers/demo/``. ``--diagram`` renders them the same
  way, at twice the size for sharp text.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
REPOSITORY = ASSETS.parent
STATIC = (
    REPOSITORY
    / "packages/mailbox-service/src/benethos_mailbox_service/web/pages/static"
)

# The C2PA manifest and its namespace: provenance of the source only.
_MANIFEST = re.compile(r"<metadata>.*?</metadata>\n?", re.S)
_NAMESPACE = ' xmlns:c2pa="http://c2pa.org/manifest"'


def plain(svg: str) -> str:
    """The image without its manifest."""
    text, count = _MANIFEST.subn("", svg)
    if count != 1:
        raise ValueError(f"expected one manifest, found {count}")
    return text.replace(_NAMESPACE, "")


# The word mark and the claim of the 3D logo are outlines of the font
# Outfit, at the weights 600 and 500, so no page needs the font. The
# canvas is as wide as the claim, which is longer than the word mark.
#
# The word mark of the 3D logo in dark mode: its face, the gradient
# "word", in light blues, its depth, the path drawn 2 below the face, in
# the blue of the icon, and the claim below it in a light blue. The icon
# keeps its colours.
_LIGHT_WORD = (
    (
        re.compile(
            r'(<linearGradient id="word"[^>]*><stop offset="0" stop-color=")'
            r'#4A78F0("/><stop offset=".55" stop-color=")#2A50D2("/>'
            r'<stop offset="1" stop-color=")#1A369F(")'
        ),
        r"\g<1>#DBEAFE\g<2>#BFDBFE\g<3>#93C5FD\g<4>",
    ),
    (
        re.compile(
            r'(<path transform="translate\(230,\d+\)" d="[^"]*" fill=")#132E86(")'
        ),
        r"\g<1>#1D4ED8\g<2>",
    ),
    (
        re.compile(
            r'(<path transform="translate\(230,\d+\)" d="[^"]*" fill=")#0F2A76(")'
        ),
        r"\g<1>#BFDBFE\g<2>",
    ),
)


def light_word(svg: str) -> str:
    """The 3D logo with a light word mark, for a dark page."""
    text = plain(svg)
    for pattern, replacement in _LIGHT_WORD:
        text, count = pattern.subn(replacement, text)
        if count != 1:
            raise ValueError(f"expected {pattern.pattern} once, found {count}")
    return text


# What is made, from which source, and how.
BUILT: dict[Path, tuple[Path, Callable[[str], str]]] = {
    STATIC / "img/icon.svg": (ASSETS / "brand/icon.svg", plain),
    STATIC / "img/logo.svg": (ASSETS / "brand/logo.svg", plain),
    STATIC / "img/logo-dark.svg": (ASSETS / "brand/logo.svg", light_word),
}


def _made(source: Path, make: Callable[[str], str]) -> bytes:
    return make(source.read_text("utf-8")).encode("utf-8")


def stale() -> list[Path]:
    """The made images that differ from what their source makes."""
    return [
        target
        for target, (source, make) in BUILT.items()
        if not target.exists() or target.read_bytes() != _made(source, make)
    ]


def build() -> None:
    for target, (source, make) in BUILT.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_made(source, make))


# --- the social preview ---------------------------------------------------

SOCIAL = ASSETS / "brand/social-preview.png"
SOCIAL_SOURCE = ASSETS / "brand/logo.svg"
SOCIAL_MARK = ASSETS / "brand/icon.svg"
# GitHub's size. It may crop the edges, so the content keeps 96 pixels
# away from the left and the right one.
SOCIAL_SIZE = (1280, 640)
_ROOT_SIZE = re.compile(r'^(<svg [^>]*?)width="([\d.]+)" height="([\d.]+)"')
# The signs of the page, drawn as lines on a field of 24 by 24.
_BOT = (
    '<rect x="4" y="7" width="16" height="12" rx="3"/>'
    '<path d="M12 3v4M9 12h.01M15 12h.01"/>'
)
_CODE = '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/>'
_PERSON = '<circle cx="12" cy="8" r="4"/><path d="M4 20c0-3.6 3.6-6 8-6s8 2.4 8 6"/>'
_SERVER = (
    '<rect x="3" y="4" width="18" height="7" rx="2"/>'
    '<rect x="3" y="13" width="18" height="7" rx="2"/>'
    '<path d="M7 7.5h.01M7 16.5h.01"/>'
)
_LINK = (
    '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
    '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>'
)
# What the page says besides the logo and its claim: who works with the
# service and through what, the mail accounts it reaches, where it runs
# and its licence, as LICENSE names it.
SOCIAL_WHO = (
    ("AI agents", "over the MCP server", _BOT),
    ("Automations", "REST API, Python client", _CODE),
    ("People", "web UI with sign-in", _PERSON),
)
SOCIAL_PROVIDERS = ("IMAP", "JMAP", "POP3", "Gmail", "Microsoft 365", "Outlook.com")
SOCIAL_HOME = "Self-hosted."
SOCIAL_LICENCE = "Open source, MIT licence."
SOCIAL_ADDRESS = "github.com/benethos-hub/mailbox"
# The panel at the right: an AI agent asks, the MCP server answers.
SOCIAL_QUESTION = "What is unread in my mailboxes?"
SOCIAL_TOOL = "search_messages"
SOCIAL_ANSWERS = (
    ("Gmail", "Invoice 0815"),
    ("Microsoft 365", "Team call"),
    ("IMAP", "Photos"),
)

_SOCIAL_STYLE = """
  html, body { margin: 0; width: 1280px; height: 640px; overflow: hidden; }
  body {
    font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    background:
      radial-gradient(circle at 88% 18%, rgba(51,95,219,.16) 0,
        rgba(51,95,219,0) 38%),
      radial-gradient(circle at 78% 92%, rgba(22,60,168,.12) 0,
        rgba(22,60,168,0) 42%),
      linear-gradient(135deg, #FBFCFF 0%, #EEF3FD 55%, #E3ECFB 100%);
    position: relative;
  }
  .grid {
    position: absolute; inset: 0;
    background-image: radial-gradient(rgba(22,60,168,.13) 1.2px,
      transparent 1.2px);
    background-size: 26px 26px;
    -webkit-mask-image: linear-gradient(90deg, transparent 35%, #000 100%);
  }
  .mark {
    position: absolute; right: -150px; top: 80px; width: 540px;
    opacity: .08; transform: rotate(-8deg);
  }
  .mark svg { width: 100%; height: auto; }
  .lines { position: absolute; left: 0; top: 0; }
  .content {
    position: absolute; left: 96px; right: 96px; top: 70px; bottom: 50px;
    display: flex; flex-direction: column;
  }
  .main { flex: 1; display: flex; justify-content: space-between; }
  .left { width: 664px; }
  /* As high as before the claim grew, so the canvas alone got wider. */
  .logo svg { height: 188px; width: auto; display: block; margin-left: -6px; }
  /* The heads, cards and pills of the architecture diagram. */
  .head {
    margin: 28px 0 12px; font-size: 13px; font-weight: 600;
    letter-spacing: .09em; text-transform: uppercase; color: #5B6B8C;
  }
  .who { display: flex; gap: 12px; }
  .card {
    flex: 1; box-sizing: border-box; height: 78px; padding: 0 12px;
    display: flex; align-items: center; gap: 11px;
    background: rgba(255,255,255,.74); border: 1.5px solid #DCE6F8;
    border-radius: 18px; box-shadow: 0 10px 30px rgba(22,60,168,.08);
    backdrop-filter: blur(6px);
  }
  .sign {
    flex: none; width: 38px; height: 38px; border-radius: 11px;
    background: #EEF3FD; color: #335FDB; display: flex;
    align-items: center; justify-content: center;
  }
  .card b, .card small { display: block; white-space: nowrap; }
  .card b { font-size: 18px; font-weight: 600; color: #0F172A; }
  .card small { font-size: 13.5px; color: #5B6B8C; margin-top: 2px; }
  .chips { display: flex; gap: 8px; }
  .chip {
    font-size: 15.5px; font-weight: 600; color: #163CA8;
    background: rgba(255,255,255,.85); border: 1.5px solid #C9D8F5;
    border-radius: 999px; padding: 6px 14px; white-space: nowrap;
  }
  /* The panel at the right, as the service of the diagram: a blue edge
     and a band on top. */
  .asks {
    align-self: flex-start; margin-top: 72px; width: 372px;
    box-sizing: border-box; overflow: hidden;
    background: rgba(255,255,255,.96); border: 2px solid #335FDB;
    border-radius: 24px;
    box-shadow: 0 24px 60px rgba(15,42,118,.22), 0 4px 12px rgba(15,42,118,.10);
  }
  .top {
    height: 64px; box-sizing: border-box; padding: 0 18px; display: flex;
    align-items: center; gap: 12px; background: #EEF3FD;
    border-bottom: 1.5px solid #C9D8F5;
  }
  .top .sign { width: 36px; height: 36px; background: #fff; }
  .top b { display: block; font-size: 18px; font-weight: 700; color: #0F2A76; }
  .top small { display: block; font-size: 13px; color: #5B6B8C; }
  .talk { padding: 18px; }
  .bubble {
    border-radius: 16px; padding: 12px 16px; font-size: 16px;
    line-height: 1.4;
  }
  .ask {
    background: #2A50D2; color: #fff; border-bottom-right-radius: 4px;
    box-shadow: 0 6px 16px rgba(22,60,168,.22);
  }
  .tool {
    display: inline-block; margin: 14px 0;
    font-family: "Cascadia Code", Consolas, monospace; font-size: 13.5px;
    color: #335FDB; background: #EEF3FD; border: 1.5px solid #C9D8F5;
    border-radius: 999px; padding: 7px 14px;
  }
  .tool b { color: #0F2A76; }
  .answer {
    background: #F1F5FB; color: #0F172A; border-bottom-left-radius: 4px;
  }
  .answer ul {
    list-style: none; padding: 0; margin: 8px 0 0; display: flex;
    flex-direction: column; gap: 6px;
  }
  .answer li {
    font-size: 14.5px; font-weight: 600; color: #163CA8; background: #fff;
    border: 1.5px solid #C9D8F5; border-radius: 999px; padding: 4px 12px;
  }
  /* The foot: where it runs and its licence at the left, the address at
     the right. */
  .foot {
    display: flex; justify-content: space-between; align-items: center;
    font-size: 18px; color: #5B6B8C; letter-spacing: .2px;
  }
  .foot > span { display: inline-flex; align-items: center; gap: 10px; }
  .foot svg { color: #335FDB; flex: none; }
  .foot strong { color: #163CA8; }
"""


# Flowing lines from the left edge that fade out towards the middle: the
# height where each starts, how far it swings, its stroke width and the
# radius of the half circle it starts at.
_SOCIAL_LINES = (
    (70, 70, 1.6, 5),
    (150, -50, 2.4, 9),
    (235, 80, 1.2, 4),
    (320, -70, 2.0, 7),
    (405, 60, 1.4, 4.5),
    (490, -60, 2.2, 11),
    (575, 50, 1.2, 5.5),
)


def _social_lines() -> str:
    """The lines as an SVG over the whole page, fading out to the right.
    Each starts at a half circle whose straight side lies on the left
    edge, from the top of its arc."""
    paths = "".join(
        f'<path d="M {r} {y} C 200 {y}, 340 {y + swing}, '
        f'560 {y + swing} S 780 {y + swing * 0.3:g}, 900 {y}" '
        f'stroke-width="{width}"/>'
        for y, swing, width, r in _SOCIAL_LINES
    )
    starts = "".join(
        f'<path d="M 0 {y - r} A {r} {r} 0 0 1 0 {y + r} Z"/>'
        for y, _, _, r in _SOCIAL_LINES
    )
    return (
        '<svg class="lines" width="1280" height="640" viewBox="0 0 1280 640">'
        '<defs><linearGradient id="fade" gradientUnits="userSpaceOnUse" '
        'x1="0" y1="0" x2="900" y2="0">'
        '<stop offset="0" stop-color="#335FDB" stop-opacity=".34"/>'
        '<stop offset=".55" stop-color="#335FDB" stop-opacity=".12"/>'
        '<stop offset="1" stop-color="#335FDB" stop-opacity="0"/>'
        "</linearGradient></defs>"
        f'<g fill="none" stroke="url(#fade)" stroke-linecap="round">{paths}</g>'
        f'<g fill="#335FDB" fill-opacity=".30">{starts}</g>'
        "</svg>"
    )


def _sign(lines: str, size: int = 22) -> str:
    """One of the signs, as an SVG in the colour of the text around it."""
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round">{lines}</svg>'
    )


def social(logo: str, mark: str) -> str:
    """The page of the social preview, in the look of the architecture
    diagram: the 3D logo with its claim, who works with the service, the
    mail accounts it reaches, and in the foot where it runs, its licence
    and where it lives. On a light blue ground with flowing lines from
    the left and the 3D icon large and faint at the right. In front of
    it, on a panel with a blue edge, an AI agent asks for mail through
    the MCP server."""
    who = "".join(
        f'<div class="card"><span class="sign">{_sign(sign)}</span>'
        f"<div><b>{name}</b><small>{how}</small></div></div>"
        for name, how, sign in SOCIAL_WHO
    )
    chips = "".join(f'<span class="chip">{p}</span>' for p in SOCIAL_PROVIDERS)
    answers = "".join(f"<li>{where}: {what}</li>" for where, what in SOCIAL_ANSWERS)
    asks = (
        f'<div class="asks"><div class="top"><span class="sign">{_sign(_BOT)}'
        "</span><div><b>An AI agent asks</b><small>through the MCP server"
        "</small></div></div>\n"
        f'<div class="talk"><div class="bubble ask">{SOCIAL_QUESTION}</div>'
        f'<div class="tool">&#9881; MCP &middot; <b>{SOCIAL_TOOL}</b>'
        "(unread=true)</div>"
        '<div class="bubble answer">Three mails in three mailboxes:'
        f"<ul>{answers}</ul></div></div></div>"
    )
    foot = (
        f'<div class="foot"><span>{_sign(_SERVER, 24)}<span>'
        f"<strong>{SOCIAL_HOME}</strong> {SOCIAL_LICENCE}</span></span>"
        f"<span>{_sign(_LINK, 20)}{SOCIAL_ADDRESS}</span></div>"
    )
    return (
        '<!doctype html>\n<html><head><meta charset="utf-8">'
        f"<style>{_SOCIAL_STYLE}</style></head>\n<body>\n"
        '<div class="grid"></div>\n'
        f"{_social_lines()}\n"
        f'<div class="mark">{plain(mark)}</div>\n'
        '<div class="content">\n<div class="main">\n<div class="left">\n'
        f'<div class="logo">{plain(logo)}</div>\n'
        f'<div class="head">Who works with it</div>\n<div class="who">{who}</div>\n'
        '<div class="head">Mail accounts</div>\n'
        f'<div class="chips">{chips}</div>\n</div>\n'
        f"{asks}\n</div>\n{foot}\n</div>\n</body></html>\n"
    )


_BROWSERS = (
    "chromium",
    "chromium-browser",
    "google-chrome",
    "chrome",
    "msedge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def _browser() -> str:
    for name in _BROWSERS:
        found = shutil.which(name) or (name if Path(name).is_file() else None)
        if found:
            return found
    raise RuntimeError("no Chromium browser found: Chrome, Edge or Chromium")


def _screenshot(
    address: str,
    target: Path,
    size: tuple[int, int],
    scale: int = 1,
    transparent: bool = False,
) -> None:
    """Render a page as a PNG with a headless browser. A transparent page
    keeps its alpha channel instead of the browser's white. A browser that
    ends well and writes nothing ends the script."""
    width, height = size
    before = target.stat().st_mtime_ns if target.exists() else 0
    background = ["--default-background-color=00000000"] if transparent else []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        subprocess.run(
            [
                _browser(),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                *background,
                f"--force-device-scale-factor={scale}",
                f"--user-data-dir={Path(folder) / 'profile'}",
                f"--window-size={width},{height}",
                f"--screenshot={target}",
                address,
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    if not target.exists() or target.stat().st_mtime_ns == before:
        raise SystemExit(f"the browser wrote no image: {target}")


def render_social() -> None:
    """Render the social preview as a PNG."""
    logo = SOCIAL_SOURCE.read_text("utf-8")
    mark = SOCIAL_MARK.read_text("utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page = Path(folder) / "social-preview.html"
        page.write_text(social(logo, mark), "utf-8")
        _screenshot(page.as_uri(), SOCIAL, SOCIAL_SIZE)


# --- the icon as PNG ------------------------------------------------------

# For whom an SVG is not enough: the MCP Registry and the Claude Desktop
# bundle of the MCP server.
ICON = ASSETS / "brand/icon.png"
ICON_SOURCE = ASSETS / "brand/icon.svg"
ICON_SIZE = (512, 512)
# The small one the MCP server names in its server info, inline as a
# data: URI, so it ships in the package and stays small.
MCP_ICON = REPOSITORY / "packages/mailbox-mcp/src/benethos_mailbox_mcp/icon.png"
MCP_ICON_SIZE = (64, 64)


def icon(svg: str, size: int = ICON_SIZE[0]) -> str:
    """The 3D icon in the middle of a square page of ``size`` pixels, as
    high as the page, on no background."""
    drawn = plain(svg)
    found = _ROOT_SIZE.match(drawn)
    if not found:
        raise ValueError("the icon names no width and height")
    width = size * float(found[2]) / float(found[3])
    placed = (
        f'{found[1]}x="{(size - width) / 2:g}" y="0" width="{width:g}" '
        f'height="{size}"' + drawn[found.end() :]
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
        f'height="{size}" viewBox="0 0 {size} {size}">\n{placed}</svg>\n'
    )


def render_icon() -> None:
    """Render the icons as PNGs with a transparent background."""
    svg = ICON_SOURCE.read_text("utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for target, size in ((ICON, ICON_SIZE), (MCP_ICON, MCP_ICON_SIZE)):
            page = Path(folder) / f"icon-{size[0]}.svg"
            page.write_text(icon(svg, size[0]), "utf-8")
            _screenshot(page.as_uri(), target, size, transparent=True)


# --- the architecture diagram ---------------------------------------------

DIAGRAM_SOURCE = ASSETS / "architecture/architecture.html"
# The page's size in CSS pixels, drawn at twice that.
DIAGRAM_SIZE = (1430, 722)
DIAGRAM_SCALE = 2
# Each image and the fragment that picks its colours on the page.
DIAGRAMS = {
    ASSETS / "architecture/architecture.png": "",
    ASSETS / "architecture/architecture-dark.png": "#dark",
}


# The diagram of a package's README, a page each in the package's folder,
# as large as the agents' diagram. The agents render theirs themselves.
PACKAGE_DIAGRAM_SIZE = (1430, 776)
PACKAGE_DIAGRAM_SOURCES = tuple(
    ASSETS / package / "architecture/architecture.html"
    for package in ("mailbox-service", "mailbox-client", "mailbox-mcp")
)


# The diagram of a demo's README, a page each in a folder named as the
# demo's under containers/demo/, as large as a package's.
DEMO_DIAGRAM_SOURCES = tuple(
    ASSETS / "demo" / demo / "architecture/architecture.html"
    for demo in ("mailbox-service", "mailbox-service-with-mcp-connector")
)


def package_diagrams(source: Path) -> dict[Path, str]:
    """The images of a package's or a demo's diagram page and their
    fragments."""
    return {
        source.with_name("architecture.png"): "",
        source.with_name("architecture-dark.png"): "#dark",
    }


def render_diagram() -> None:
    """Render the architecture diagrams as PNGs, light and dark."""
    pages = {DIAGRAM_SOURCE: (DIAGRAMS, DIAGRAM_SIZE)} | {
        source: (package_diagrams(source), PACKAGE_DIAGRAM_SIZE)
        for source in (*PACKAGE_DIAGRAM_SOURCES, *DEMO_DIAGRAM_SOURCES)
    }
    for source in pages:
        if not source.is_file():
            raise SystemExit(f"no page of the diagram: {source}")
    for source, (images, size) in pages.items():
        for target, fragment in images.items():
            _screenshot(source.as_uri() + fragment, target, size, DIAGRAM_SCALE)


def main(arguments: list[str]) -> int:
    if arguments == ["--check"]:
        names = [path.relative_to(REPOSITORY).as_posix() for path in stale()]
        for name in names:
            print(f"out of date: {name}", file=sys.stderr)
        return 1 if names else 0
    if arguments == ["--social"]:
        render_social()
        return 0
    if arguments == ["--diagram"]:
        render_diagram()
        return 0
    if arguments == ["--icon"]:
        render_icon()
        return 0
    if arguments:
        print(
            "usage: build.py [--check | --social | --diagram | --icon]",
            file=sys.stderr,
        )
        return 2
    build()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
