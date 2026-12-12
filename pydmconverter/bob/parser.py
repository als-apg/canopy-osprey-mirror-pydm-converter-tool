"""Parse Phoebus Display Builder ``.bob`` XML (legacy BOY ``.opi`` fields are tolerated).

The parser is deliberately thin: it turns the XML into a neutral tree of
``BobWidget`` / ``BobRule`` / ``BobScript`` / ``BobAction`` objects and leaves all
interpretation (class mapping, value coercion, rule lowering) to the lowering
modules. Leaf properties are kept as their text; structured properties (fonts,
colours, points, ...) are kept as the ``ET.Element`` so later stages can read
whatever sub-structure they need.

Three things happen here because every consumer needs them done first:

* Group macros: a ``<group>``'s (or ``<tabs>``') own ``<macros>`` apply to it and everything
  under it (Phoebus ``GroupWidget.expandMacros``): each value is expanded against the
  enclosing scope, an inner definition wins over an outer one, and every ``$(NAME)`` /
  ``${NAME}`` of a name in scope is substituted in the descendants' props, names, rule
  and script PV lists, rule conditions and values, action fields and macros, and in an
  embedded display's own macro values. The scope itself is kept on each widget
  (``BobWidget.macro_scope``): Phoebus hands a widget's effective macros on to an
  embedded display, an opened display and a navigation tab, so the adapter emits the
  scope under those widgets' own macros (:func:`handed_macros`; a display macro whose
  value reads a name the list sets is declared on the screen instead). A display's own ``<macros>`` open the scope:
  Phoebus expands them over the macros the display is handed, so they win. A reference
  to a name outside the scope (handed in at runtime) stays for the runtime.
* Widget-scope macro: ``$(pv_name)`` / ``${pv_name}`` inside a widget's action
  ``pv_name``/``value`` fields and its rule/script PV lists refers to the
  widget's own ``pv_name`` property, so it is substituted in place.
* Script files named by ``<script file=...>`` are read from beside the input
  file when present; otherwise only the path is kept.

Uses stdlib ``xml.etree.ElementTree``; expat does not fetch external entities
and bounds entity expansion, which is sufficient for local display files.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydmconverter.bob.bob_qt import default_size
from pydmconverter.edm.parser_helpers import resolve_inside
from pydmconverter.ir.macros import LITERAL_BRACE, LITERAL_PAREN, valid_macro_name

__all__ = [
    "BobAction",
    "BobDisplay",
    "BobParseError",
    "BobRule",
    "BobScript",
    "BobTab",
    "BobWidget",
    "EMBEDDED_SCRIPT_FILES",
    "parse_bob",
    "prop_text",
    "walk_widgets",
]

# Child tags of <widget>/<display> that are structural, not plain props.
_STRUCTURAL_TAGS = frozenset({"widget", "name", "macros", "rules", "scripts", "actions"})
# Widget types whose own ``<macros>`` apply to everything under them (Phoebus ``expandMacros``).
_SCOPE_TYPES = frozenset({"group", "tabs"})

# Script ``file`` markers for inline scripts (Phoebus and BOY spellings).
EMBEDDED_SCRIPT_FILES = frozenset({"EmbeddedPy", "EmbeddedJs", "EmbeddedPython", "EmbeddedJavaScript"})


def script_file_path(base_dir: Path | None, file: str, *, confine: bool) -> Path | None:
    """Where a script or execute-action file named by a display may be read, or None.

    None for an inline marker or a display with no directory. With ``confine`` (untrusted
    input) also None for a name that resolves outside ``base_dir``: absolute, ``..`` or a
    symlink out, so an upload cannot make the converter read the server's files.
    """
    if base_dir is None or not file or file in EMBEDDED_SCRIPT_FILES:
        return None
    if confine:
        return resolve_inside(base_dir, file, [base_dir.resolve()])
    return base_dir / file


_PV_NAME_MACRO_RE = re.compile(r"\$\(pv_name\)|\$\{pv_name\}")
# One ``$(NAME)`` or ``${NAME}`` reference (no nesting); the name is group 1 or 2.
_CLOSERS = {"(": ")", "{": "}"}


class BobParseError(ValueError):
    """The input is not well-formed XML or not a display file."""


@dataclass
class BobAction:
    """One ``<action>`` of a widget: its type, description and fields."""

    type: str
    description: str = ""
    # Leaf fields as text; a nested ``<macros>`` becomes ``dict[str, str]``.
    fields: dict = field(default_factory=dict)


@dataclass
class BobRule:
    """One ``<rule>``: target property, PVs and ``(condition, value)`` pairs."""

    name: str
    prop_id: str
    out_exp: bool
    pvs: list[tuple[str, bool]] = field(default_factory=list)
    # (bool_exp, value). Value is the text of ``<value>``/``<expression>``, or
    # the serialized ``<value>`` element when it carries structure (e.g. a colour).
    expressions: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class BobScript:
    """One ``<script>``: file or embedded text plus its PVs."""

    name: str
    file: str
    text: str | None
    pvs: list[tuple[str, bool]] = field(default_factory=list)


@dataclass
class DisplayMacros:
    """A display's own ``<macros>``, shared by every widget of the display."""

    #: The values, expanded as Phoebus expands them (a name handed in at runtime stays).
    scope: dict[str, str] = field(default_factory=dict)
    #: The ones :func:`handed_macros` declares on the screen instead of writing them
    #: into a macro list, in the order first met.
    declared: dict[str, str] = field(default_factory=dict)


@dataclass
class BobTab:
    """One page of a ``tabs`` widget: its ``<name>`` and the widgets of its ``<children>``."""

    name: str
    children: list[BobWidget] = field(default_factory=list)


@dataclass
class BobWidget:
    """A parsed ``<widget>`` with its props, children, rules, scripts and actions."""

    type: str
    name: str
    props: dict[str, ET.Element | str] = field(default_factory=dict)
    children: list[BobWidget] = field(default_factory=list)
    rules: list[BobRule] = field(default_factory=list)
    scripts: list[BobScript] = field(default_factory=list)
    actions: list[BobAction] = field(default_factory=list)
    #: The widget's own ``<macros>``, values expanded in the enclosing scope.
    macros: dict[str, str] = field(default_factory=dict)
    #: The group macros in force at this widget (for a group, including its own). What
    #: Phoebus hands on with the widget's effective macros: to an embedded display, an
    #: opened display or a navigation tab, under the widget's own ``macros``.
    macro_scope: dict[str, str] = field(default_factory=dict)
    type_id: str | None = None
    # ``<actions execute_as_one="true">`` (BOY: ``hook_all``): one click runs every
    # action in order. False, the Phoebus default, makes an action button with two or
    # more actions a menu that runs the one picked.
    actions_as_one: bool = False
    #: A ``tabs`` widget's pages, in document order. Their widgets are also the widget's
    #: ``children`` (every page's, in page order), so a walk over children sees them.
    tabs: list[BobTab] = field(default_factory=list)
    #: The display's own macros (shared); ``None`` for a widget parsed on its own.
    display: DisplayMacros | None = None
    #: The widget's ``version`` attribute (``""`` when absent); a file older than the
    #: widget's model version reads some props differently (``groups.legacy_colors``).
    version: str = ""


@dataclass
class BobDisplay:
    """A parsed ``<display>``: top-level props, widgets and macros."""

    name: str
    props: dict[str, ET.Element | str] = field(default_factory=dict)
    widgets: list[BobWidget] = field(default_factory=list)
    macros: dict[str, str] = field(default_factory=dict)
    path: Path | None = None
    #: The display's own macros as every widget shares them.
    display_macros: DisplayMacros = field(default_factory=DisplayMacros)


def prop_text(value: object) -> str:
    """Text of a prop or action field: an element's text, a string as is, else ``""``."""
    if isinstance(value, ET.Element):
        return value.text or ""
    return value if isinstance(value, str) else ""


def walk_widgets(widgets: Iterable[BobWidget]) -> Iterator[BobWidget]:
    """Every widget of the tree, depth-first in document order."""
    for widget in widgets:
        yield widget
        yield from walk_widgets(widget.children)


_REFERENCE_NAME_RE = re.compile(r"(?<!\\)\$[({]([A-Za-z_][A-Za-z0-9_]*)")


def handed_macros(widget: BobWidget, own: Mapping[str, str]) -> dict[str, str]:
    """The macro list ``widget`` hands a display: its effective macros under ``own``.

    Phoebus expands a display's own macro against the macros the display was handed,
    so in ``Z=$(P)_z`` P is the caller's even where ``own`` sets P. The runtime reads a
    reference in a list from the list when the list sets that name, so such a macro is
    not written into the list: it is noted in ``widget.display.declared``, for the
    screen to declare, and the runtime hands it on from there.
    """
    merged = {**widget.macro_scope, **own}
    display = widget.display
    if display is None:
        return merged
    for name, value in widget.macro_scope.items():
        if name in own or display.scope.get(name) != value or valid_macro_name(name) != name:
            continue
        if own.keys() & set(_REFERENCE_NAME_RE.findall(value)):
            display.declared.setdefault(name, value)
            del merged[name]
    return merged


def parse_bob(path_or_bytes: str | Path | bytes, *, confine_file_refs: bool = False) -> BobDisplay:
    """Parse a ``.bob`` file path or raw XML bytes into a ``BobDisplay``.

    ``confine_file_refs`` is for untrusted input: a ``<script file=...>`` is read only
    when it resolves inside the display's directory (see :func:`script_file_path`).
    Raises ``BobParseError`` on malformed XML or a root that is not ``<display>``.
    """
    path: Path | None = None
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        path = Path(path_or_bytes)
        data = path.read_bytes()
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        where = f"{path}: " if path else ""
        raise BobParseError(f"{where}malformed display XML: {exc}") from exc
    if root.tag != "display":
        raise BobParseError(f"expected <display> root element, got <{root.tag}>")

    base_dir = path.parent if path is not None else None
    macros = _macros(root.find("macros"))
    # Phoebus expands a display's own macros over the ones it is handed, so they win
    # over a caller's, an embed's and an action's: they are substituted like a group's.
    scope = _group_scope({}, macros)
    name = _child_text(root, "name")
    # Phoebus reads $(DNAME), the display's name, before any macro (MacroOrPropertyProvider).
    builtins = {"DNAME": name}
    display = BobDisplay(
        name=name,
        props=_props(root),
        widgets=[_widget(w, base_dir, confine_file_refs, scope, builtins) for w in root.findall("widget")],
        macros=macros,
        path=path,
        display_macros=DisplayMacros(scope=dict(scope)),
    )
    for widget in walk_widgets(display.widgets):
        widget.display = display.display_macros
    return display


def _text(el: ET.Element | None) -> str:
    return "" if el is None or el.text is None else el.text


def _child_text(el: ET.Element, tag: str) -> str:
    return _text(el.find(tag))


def _props(el: ET.Element) -> dict[str, ET.Element | str]:
    props: dict[str, ET.Element | str] = {}
    for child in el:
        if child.tag in _STRUCTURAL_TAGS:
            continue
        props[child.tag] = child if len(child) else _text(child)
    return props


def _macros(el: ET.Element | None) -> dict[str, str]:
    if el is None:
        return {}
    # BOY's <include_parent_macros> is a flag, not a macro.
    return {m.tag: _text(m) for m in el if m.tag != "include_parent_macros"}


def _pvs(el: ET.Element) -> list[tuple[str, bool]]:
    # Phoebus: <pv_name trig="true">; BOY: <pv trig="true">.
    return [(_text(p), p.get("trig", "true").strip().lower() != "false") for p in el if p.tag in ("pv_name", "pv")]


def _action(el: ET.Element) -> BobAction:
    fields: dict = {}
    description = ""
    for child in el:
        if child.tag == "description":
            description = _text(child)
        elif child.tag == "macros":
            fields["macros"] = _macros(child)
        elif child.tag == "script":
            # Phoebus <script file="..">: the file is an attribute, kept with any <text>.
            fields["script"] = child
        else:
            fields[child.tag] = child if len(child) else _text(child)
    return BobAction(type=el.get("type", ""), description=description, fields=fields)


def _rule(el: ET.Element) -> BobRule:
    expressions: list[tuple[str, str]] = []
    for exp in el.findall("exp"):
        value_el = exp.find("value")
        if value_el is None:
            value_el = exp.find("expression")
        if value_el is None:
            value = ""
        elif len(value_el):
            value = ET.tostring(value_el, encoding="unicode").strip()
        else:
            value = _text(value_el)
        expressions.append((exp.get("bool_exp", ""), value))
    return BobRule(
        name=el.get("name", ""),
        prop_id=el.get("prop_id", ""),
        out_exp=el.get("out_exp", "false").strip().lower() == "true",
        pvs=_pvs(el),
        expressions=expressions,
    )


def _script(el: ET.Element, base_dir: Path | None, confine: bool) -> BobScript:
    file = el.get("file")
    if file is None:  # BOY: <path pathString="..."/>
        path_el = el.find("path")
        file = (path_el.get("pathString") if path_el is not None else None) or ""
    text_el = el.find("text")
    if text_el is None:
        text_el = el.find("scriptText")
    text: str | None = text_el.text if text_el is not None else None
    candidate = script_file_path(base_dir, file, confine=confine)
    if text is None and candidate is not None and candidate.is_file():
        text = candidate.read_text(encoding="utf-8", errors="replace")
    return BobScript(name=el.get("name", ""), file=file, text=text, pvs=_pvs(el))


def _widget(
    el: ET.Element, base_dir: Path | None, confine: bool, scope: Mapping[str, str], builtins: Mapping[str, str]
) -> BobWidget:
    """Parse one ``<widget>``; ``scope`` is the group macros in force around it, ``builtins``
    the names Phoebus reads before any macro (``DNAME``)."""
    type_id = el.get("typeId")
    wtype = el.get("type") or type_id or ""
    props = _props(el)
    props.setdefault("x", "0")
    props.setdefault("y", "0")

    own_macros = _macros(el.find("macros"))
    # A widget's macros are expanded in the enclosing scope and apply to the widget
    # itself (an embedded display's file reads them); a group's also to everything under it.
    effective = _group_scope(scope, own_macros)
    macros = {name: effective[name] for name in own_macros}
    if wtype in _SCOPE_TYPES:
        scope = effective

    actions_el = el.find("actions")
    rules_el = el.find("rules")
    scripts_el = el.find("scripts")
    tabs = _tabs(el, base_dir, confine, scope, builtins) if wtype == "tabs" else []
    widget = BobWidget(
        type=wtype,
        name=_child_text(el, "name"),
        props=props,
        children=[_widget(c, base_dir, confine, scope, builtins) for c in el.findall("widget")]
        + [child for tab in tabs for child in tab.children],
        rules=[_rule(r) for r in rules_el.findall("rule")] if rules_el is not None else [],
        scripts=[_script(s, base_dir, confine) for s in scripts_el.findall("script")] if scripts_el is not None else [],
        actions=[_action(a) for a in actions_el.findall("action")] if actions_el is not None else [],
        macros=macros,
        macro_scope=dict(scope),
        type_id=type_id,
        actions_as_one=actions_el is not None
        and any(actions_el.get(attr, "").strip().lower() == "true" for attr in ("execute_as_one", "hook_all")),
        tabs=tabs,
        version=el.get("version", ""),
    )
    _map_text(widget, lambda text: _expand(text, builtins), action_macros=False)
    _apply_scope(widget, effective)
    _substitute_pv_name(widget)
    _apply_properties(widget, effective)
    _map_text(widget, _unescape, action_macros=False)
    return widget


def _tabs(
    el: ET.Element, base_dir: Path | None, confine: bool, scope: Mapping[str, str], builtins: Mapping[str, str]
) -> list[BobTab]:
    """The pages of a ``tabs`` widget: ``<tabs><tab><name/><children><widget/>...``."""
    tabs_el = el.find("tabs")
    if tabs_el is None:
        return []
    pages: list[BobTab] = []
    for tab in tabs_el.findall("tab"):
        children_el = tab.find("children")
        widgets = children_el.findall("widget") if children_el is not None else []
        pages.append(
            BobTab(
                name=_expand(_child_text(tab, "name"), scope),
                children=[_widget(c, base_dir, confine, scope, builtins) for c in widgets],
            )
        )
    return pages


def _expand(text: str, scope: Mapping[str, str]) -> str:
    """``text`` with every ``$(NAME)``/``${NAME}`` whose name is in ``scope`` replaced.

    Follows Phoebus ``MacroHandler.replace``: ``$(NAME=default)`` counts as a reference
    to ``NAME``; a name may itself be built of references (``$(P$(I))`` reads ``P1`` when
    ``I`` is ``1``); an escaped ``\\$(NAME)`` is not a reference. A value is expanded
    again, so ``A=$(S):X`` resolves when the scope also has ``S``; within its own value a
    name is not in scope, so the expansion ends. A reference to a name outside the scope
    (handed in at runtime) is kept, with the references inside it expanded.
    """
    if not scope or "$" not in text:
        return text
    out: list[str] = []
    i = 0
    while (start := _reference_start(text, i)) != -1:
        end = _closing_brace(text, start + 1)
        if end == -1:
            break
        out.append(text[i:start])
        body = _expand(text[start + 2 : end], scope)
        replacement = scope.get(body.split("=", 1)[0])
        if replacement is None:
            out.append(text[start : start + 2] + body + text[end])
        else:
            name = body.split("=", 1)[0]
            out.append(_expand(replacement, {key: val for key, val in scope.items() if key != name}))
        i = end + 1
    out.append(text[i:])
    return "".join(out)


def _reference_start(text: str, start: int) -> int:
    """The index of the next ``$(`` or ``${`` from ``start`` that no backslash escapes, else -1."""
    i = text.find("$", start)
    while i != -1:
        if i + 1 < len(text) and text[i + 1] in _CLOSERS and (i == 0 or text[i - 1] != "\\"):
            return i
        i = text.find("$", i + 1)
    return -1


def _closing_brace(text: str, open_at: int) -> int:
    """The index of the brace closing the one at ``open_at``, nested braces of either
    kind and backslash-escaped characters skipped (Phoebus ``findClosingBrace``); else -1."""
    closer = _CLOSERS[text[open_at]]
    i = open_at + 1
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 1
        elif char == closer:
            return i
        elif char in _CLOSERS:
            i = _closing_brace(text, i)
            if i == -1:
                return -1
        i += 1
    return -1


def _unescape(text: str) -> str:
    """Phoebus's last step: an escaped ``\\$`` is a plain ``$``. An escaped
    ``\\$(NAME)``/``\\${NAME}`` is marked literal (:data:`LITERAL_PAREN`,
    :data:`LITERAL_BRACE`) so that nothing downstream reads it as a reference; the IR
    builder writes it escaped again, which the runtime shows as ``$(NAME)``."""
    if "\\$" not in text:
        return text
    return text.replace("\\$(", "$" + LITERAL_PAREN).replace("\\${", "$" + LITERAL_BRACE).replace("\\$", "$")


def _group_scope(scope: Mapping[str, str], own: Mapping[str, str]) -> dict[str, str]:
    """The scope under a group: ``scope`` with the group's ``own`` macros added.

    Like Phoebus ``Macros.expandValues``, each value is expanded against the enclosing
    scope plus the group's earlier macros, so ``P=$(P):SUB`` reads the outer ``P`` and a
    reference to a name outside the scope (handed in at runtime) stays for the runtime.
    """
    merged = dict(scope)
    for name, value in own.items():
        merged[name] = _expand(value, merged)
    return merged


def _apply_scope(widget: BobWidget, scope: Mapping[str, str]) -> None:
    """Substitute the group macros in ``scope`` throughout ``widget`` (not its children).

    Covers the name, every prop (leaf text, or the text of every element of a structured
    prop such as a trace's ``y_pv``), rule PVs, conditions and values, script PVs, action
    fields and action macros. Script bodies are left alone: Phoebus does not expand
    macros in them either (a script reads ``widget.getEffectiveMacros()`` itself).
    """
    if scope:
        _map_text(widget, lambda text: _expand(text, scope), action_macros=True)


def _apply_properties(widget: BobWidget, scope: Mapping[str, str]) -> None:
    """Substitute a reference no macro sets that names one of the widget's own text
    properties (``$(name)``, ``$(type)``, ``$(width)``), as Phoebus's
    ``MacroOrPropertyProvider`` does after the macros. Position and size not written
    take Phoebus's defaults. A macro handed in at runtime under such a name loses to the
    property here; Phoebus would read the macro."""
    width, height = default_size(widget.type)
    properties = {"type": widget.type, "name": widget.name, "width": str(width), "height": str(height)}
    properties.update((key, value) for key, value in widget.props.items() if isinstance(value, str))
    for name in scope:
        properties.pop(name, None)
    # The tooltip is expanded on hover, with the live ``$(pv_value)``; the adapter reads it.
    tooltip = widget.props.get("tooltip")
    # Action macros are expanded with the macros alone (Phoebus ``Macros.expandValues``).
    _map_text(widget, lambda text: _expand(text, properties), action_macros=False)
    if tooltip is not None:
        widget.props["tooltip"] = tooltip


def _map_text(widget: BobWidget, fn: Callable[[str], str], *, action_macros: bool) -> None:
    """Apply ``fn`` to every macro-expanded text of ``widget`` (see :func:`_apply_scope`)."""
    widget.name = fn(widget.name)
    for key, value in widget.props.items():
        if isinstance(value, str):
            widget.props[key] = fn(value)
        else:
            for element in value.iter():
                if element.text:
                    element.text = fn(element.text)
    for rule in widget.rules:
        rule.pvs = [(fn(pv), trig) for pv, trig in rule.pvs]
        rule.expressions = [(fn(cond), fn(value)) for cond, value in rule.expressions]
    for script in widget.scripts:
        script.pvs = [(fn(pv), trig) for pv, trig in script.pvs]
    for action in widget.actions:
        action.description = fn(action.description)
        for key, value in action.fields.items():
            if isinstance(value, str):
                action.fields[key] = fn(value)
            elif isinstance(value, dict) and action_macros:
                action.fields[key] = {name: fn(text) for name, text in value.items()}


def _substitute_pv_name(widget: BobWidget) -> None:
    """Replace the widget-scope ``$(pv_name)`` macro with the widget's own PV."""
    own = widget.props.get("pv_name")
    if not isinstance(own, str) or not own:
        return

    def sub(value: str) -> str:
        return _PV_NAME_MACRO_RE.sub(lambda _m: own, value)

    for action in widget.actions:
        for key in ("pv_name", "value"):
            if isinstance(action.fields.get(key), str):
                action.fields[key] = sub(action.fields[key])
    for rule in widget.rules:
        rule.pvs = [(sub(pv), trig) for pv, trig in rule.pvs]
    for script in widget.scripts:
        script.pvs = [(sub(pv), trig) for pv, trig in script.pvs]
