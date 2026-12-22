"""What a component of the templates takes from the page around it. A name
the page does not set raises there, and the page answers 500: so a
component reads what ``render`` always sets, and everything else is a
parameter. A part that reloads itself sets less (``render_part``)."""

from __future__ import annotations

from dataclasses import dataclass, field

import jinja2
import pytest
from jinja2 import meta, nodes

from benethos_mailbox_service.web.pages.templates import templates

ENV = templates.env
# What ``render`` sets on every page.
ALWAYS = {
    "csrf",
    "err",
    "err_field",
    "err_marked",
    "factor_on",
    "left_typed",
    "me",
    "msg",
    "nav",
    "open_dialog",
    "open_first",
    "own_page",
    "page",
    "request",
    "zone",
}
# What ``render_part`` sets, beside what its route hands in.
IN_A_PART = {"me", "request", "zone"}
PARTS = ("partials/accounts_table.html", "partials/service_card.html")

# A macro by the file that holds it and its name.
Key = tuple[str, str]


@dataclass
class File:
    """A template: what it reads itself outside its macros, its macros
    with what each reads, and what it imports: by the name here, the
    macro and whether it sees the page."""

    reads: set[str] = field(default_factory=set)
    macros: dict[str, set[str]] = field(default_factory=dict)
    imports: dict[str, tuple[Key, bool]] = field(default_factory=dict)
    includes: list[str] = field(default_factory=list)


def _read(name: str, source: str) -> File:
    tree = ENV.parse(source)
    found = File(reads=meta.find_undeclared_variables(tree) - set(ENV.globals))
    own = {
        target.name
        for one in tree.body
        for assign in ([one] if isinstance(one, nodes.Assign) else [])
        for target in assign.target.find_all(nodes.Name)
    } | {
        one.target.name
        for one in tree.find_all(nodes.Assign)
        if isinstance(one.target, nodes.Name) and one in tree.body
    }
    for taken in tree.find_all(nodes.FromImport):
        assert isinstance(taken.template, nodes.Const)
        for each in taken.names:
            macro, here = each if isinstance(each, tuple) else (each, each)
            key = (taken.template.value, macro)
            found.imports[here] = (key, taken.with_context)
    for included in tree.find_all(nodes.Include):
        if isinstance(included.template, nodes.Const):
            found.includes.append(included.template.value)
    for macro in tree.find_all(nodes.Macro):
        alone = nodes.Template([macro])
        alone.set_environment(ENV)
        read = meta.find_undeclared_variables(alone) - set(ENV.globals) - own
        # One set in a branch counts as undeclared after it.
        stored = {n.name for n in macro.find_all(nodes.Name) if n.ctx == "store"}
        found.macros[macro.name] = read - stored - {"caller"}
    return found


def _files() -> dict[str, File]:
    assert ENV.loader is not None
    return {
        name: _read(name, ENV.loader.get_source(ENV, name)[0])
        for name in ENV.loader.list_templates()
        if name.endswith(".html")
    }


def _of_the_page(files: dict[str, File], name: str, read: set[str]) -> set[str]:
    """``read`` in the file ``name``, without the macros it can call, and
    with what those take from the page."""
    file, found = files[name], set()
    waiting, seen = [(name, each) for each in read], set[Key]()
    while waiting:
        here, each = waiting.pop()
        file = files[here]
        if each in file.macros:
            key = (here, each)
        elif each in file.imports:
            key = file.imports[each][0]
        else:
            found.add(each)
            continue
        if key not in seen:
            seen.add(key)
            waiting += [(key[0], one) for one in files[key[0]].macros[key[1]]]
    return found


def _strays(files: dict[str, File]) -> list[str]:
    """What a component reads from the page that not every page sets, and
    an import that hides the page from a macro which reads it."""
    found = []
    for name, file in files.items():
        if name.startswith("components/"):
            for macro, read in file.macros.items():
                stray = _of_the_page(files, name, read) - ALWAYS
                found += [f"{name} {macro} reads {each}" for each in sorted(stray)]
        for (origin, macro), sees in file.imports.values():
            if not sees and _of_the_page(files, origin, {macro}):
                found.append(f"{name} imports {macro} without context")
    return found


def test_a_component_reads_what_every_page_sets() -> None:
    assert _strays(_files()) == []


@pytest.mark.parametrize("part", PARTS)
def test_a_part_that_reloads_itself_reads_what_it_is_given(part: str) -> None:
    """Its own names its route hands in, such as the rows. What only a
    whole page sets, such as the token of a form, raises at the reload."""
    files = _files()
    names = [part, *files[part].includes]
    for name in names:
        read = _of_the_page(files, name, files[name].reads | set(files[name].imports))
        assert read & (ALWAYS - IN_A_PART) == set(), name


def test_a_name_a_page_forgets_is_found() -> None:
    files = _files()
    ui = "components/ui.html"
    files["components/new.html"] = _read(
        "components/new.html",
        f'{{% from "{ui}" import action %}}'
        "{% macro proof(ways) %}{% if needs_code %}{{ ways }}{% endif %}{% endmacro %}",
    )
    assert _strays(files) == [
        "components/new.html proof reads needs_code",
        "components/new.html imports action without context",
    ]


def test_a_name_nobody_set_is_an_error_and_no_empty_text() -> None:
    assert ENV.undefined is jinja2.StrictUndefined
