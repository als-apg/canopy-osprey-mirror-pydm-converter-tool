"""caQtDM ``.ui`` front-end: caQtDM ``.ui`` XML -> SourceNode tree -> ScreenIR.

The orchestrator runs, in order:

1. :func:`parse_caqtdm_ui` reads the file into a :class:`CaWidget` tree. Only malformed XML
   raises.
2. The frame-macro pre-pass walks the tree with the ``caFrame`` macro map in force. As in
   caQtDM (caQtDM_Lib.cpp treatMacro), a ``caFrame``'s ``macro`` property, after the outer map
   is substituted into it, replaces the map for its children, and an empty one inherits. The map
   is substituted into every string property of every descendant except a ``caCalc`` (caQtDM
   resolves those with the screen's macros). Below a non-empty map a ``$(K=default)`` the map does
   not define takes its default; any other undefined macro stays unresolved text with a warning
   and never becomes a screen macro.
3. :func:`_plan_pages` decides which ``<connection>`` switches a page (below), then
   :func:`softpv.collect` fills the soft-channel tables (and the ``localChannels`` its caCalc and
   genSoftPV channels declare), then :func:`macro_chooser.plan` decides
   which connections into a caReplaceMacro bind a chooser channel, giving a sender without a
   channel a ``loc://`` channel the screen declares in ``localChannels``.
4. The tree is lowered parent before children. A class with a lowerer in some family module's
   ``LOWERERS`` is lowered by it; any other caQtDM class becomes an ``unknown-widget``
   placeholder carrying its class and properties; every other class is delegated to the ``.ui``
   front-end's :func:`widget_to_source`, so PyDM and plain Qt widgets come out as they do there.
   caQtDM substitutes macros in three plain Qt classes only (``QTabWidget``, ``QGroupBox``,
   ``QTextBrowser``), so for those the frame map (or, outside a frame, :func:`normalize_text`) is
   applied to the delegated node's string properties. The orchestrator attaches the lowered
   children to each node; a widget whose conversion raises becomes a placeholder naming the
   failure, its children still lowered under it. Window chrome (``QMenuBar``, ``QMenu``,
   ``QStatusBar``) produces no node, and a ``QMainWindow``'s central widget is the window body.
5. :func:`_emit_pages` writes the page switches onto the lowered nodes; then :mod:`visibility`,
   :mod:`colors`, :func:`window.run` (a button's window command into a ``wmSignalPropagator`` becomes an
   action on the button) and :mod:`guards` each sweep the lowered nodes; then every
   node takes what its hover shows (:mod:`hover`) and every ``frame`` node is cut to what the pinned spec
   declares, its fill a filled ``rectangle`` and its other losses warned (:func:`_frames`).
6. Geometry becomes absolute (:func:`_absolute`): Qt saves a child's rect relative to its parent,
   the Screen IR places every node on the screen canvas (as the EDM and Phoebus paths emit it).
7. :meth:`IRBuilder.build_screen` builds the screen, stamped ``caqtdm-converter``, titled as caQtDM
   titles the window (caQtDM_Lib.cpp:725-739): the root's ``Title`` property when set, else the
   file name. A pass over the built screen then resolves each ``selectsPage.target`` to the
   built id of its container (:func:`_page_targets`).

Page switching (contract ``selectsPage`` / ``pageChannel``). A connection into a ``QTabWidget``,
``QStackedWidget`` or ``QToolBox``'s ``setCurrentIndex(int)``, or a ``caDoubleTabWidget``'s
``setRow(int)`` / ``setCol(int)`` (axis row / column), is carried when its sender is:

- a ``caChoice`` ``clicked(int)``: the radio group's ``selectsPage`` (page = the clicked state);
- a ``caMenu`` ``activated(int)``: the combobox's ``selectsPage``, ``offset`` 1 when its
  ``labelDisplay`` row is shown (camenu.cpp: the label is item 0);
- a ``caMessageButton`` ``pressClicked(int)`` / ``releaseClicked(int)``: the button's ``selectsPage``
  with ``page`` = the message as ``QString::toInt`` reads it (empty or not an integer: 0). Both take
  effect at press; when both target one container the release page wins, since caQtDM emits it
  second (camessagebutton.cpp:53-61);
- a ``caCalc`` ``emitSignal(int)``: the container's ``pageChannel`` = the calc's channel (a
  ``calc://`` URL the builder interns as ``formula://``, or ``loc://<name>`` for a local or
  uncarried calc), its ``eventSignal`` as the trigger (onFirstChange first, onAnyChange change,
  TriggerZeroToOne rise, TriggerOneToZero fall; Never or absent selects nothing, with a warning)
  and its ``initialValue`` (cacalc.cpp:54-131). A calc into several containers sets each. caQtDM
  gives every scalar caCalc its initialValue in the first pass (caqtdm_lib.cpp:1623-1626), so an
  onFirstChange calc selects the initialValue page at open and never another, whether or not its calc
  is converted: it keeps its ``pageChannel`` either way. An onAnyChange calc that is not converted
  emits that initialValue too, so the container opens on that page (``activeTab``) and is never
  switched afterwards, with a warning on the calc; a rise or fall calc that is not converted switches
  nothing (no ``pageChannel``; the container opens on its ``currentIndex``), with a warning on the
  calc.

Several senders into one container are normal. A second caCalc into one container, and a second
container for one choice, menu or button, warn and are not carried (the first is). A
``setCurrentIndex`` into a ``caDoubleTabWidget`` switches nothing in caQtDM (its argument is
ignored, cadoubletabwidget.cpp:312-326): it warns and is not carried; so does a row or column
switch into one whose pages do not form a dense ``Page_<row>_<col>`` grid
(:func:`graphics.double_tab_grid`). A decided connection never takes the guards' generic receiver
warning. The guards lift the non-current stack page guard from a switched stack and split a
sender's guard outcome (:mod:`guards`).

Multi-page containers. A ``QTabWidget``, ``QToolBox`` or ``QStackedWidget`` becomes a ``tabs``
node whose ``tabNames`` are the pages' ``title`` (``label`` for a ``QToolBox``) attributes and
whose ``activeTab`` is ``currentIndex``; its pages sit at the page body under the header band
(:func:`~pydmconverter.caqtdm.parser.page_band`). A stacked widget has no header: empty names
and a zero band, so only its current page shows.

Stylesheet backgrounds. The window background (a ``#centralwidget`` rule on the window, or the
root's or central widget's own rule) is the screen background; a multi-page container's rule
for its pages (selector ending in ``QWidget``) is the ``tabs`` background; a plain ``QWidget``
container's own background is a filled rectangle under its children. Every other stylesheet
rule of those widgets is listed in a warning as not carried.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydmconverter.caqtdm import colors, guards, hover, reasons, softpv, visibility
from pydmconverter.caqtdm.channels import SCHEME_RE, channel_address, keep_pv_access
from pydmconverter.caqtdm.classes import CAQTDM_CLASSES
from pydmconverter.caqtdm.macros import (
    MacroScope,
    macro_scope,
    normalize_text,
    parse_macro_definitions,
    unresolved_macro_defaults,
)
from pydmconverter.caqtdm.parser import (
    MULTI_PAGE_CLASSES,
    CaConnection,
    CaScreen,
    CaWidget,
    page_band,
    parse_caqtdm_ui,
)
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.passes import warn as _note
from pydmconverter.caqtdm.widgets import (
    buttons,
    graphics,
    images,
    include,
    indicators,
    inputs,
    macro_chooser,
    misc_displays,
    navigation,
    plots,
    tables,
    text,
    window,
)
from pydmconverter.edm.display_roots import path_below_root, resolve_display_roots
from pydmconverter.edm.parser_helpers import SearchPaths
from pydmconverter.ir.builder import UNKNOWN_WIDGET_TYPE, IRBuilder
from pydmconverter.ir.model import ScreenIR, WidgetNode
from pydmconverter.ir.registry import RegistryClient, VendoredRegistry
from pydmconverter.ir.source import SourceNode, conversion_failure
from pydmconverter.ui.ir_adapter import _shell_only_macros, widget_to_source

__all__ = ["SOURCE_TYPE", "Context", "caqtdm_file_to_ir"]

logger = logging.getLogger(__name__)

SOURCE_TYPE = "caqtdm-converter"

LAYOUT_WARNING = "{name} has no geometry rect (likely in a Qt layout); using (0,0,0,0)"
LAYOUT_APPROX_WARNING = (
    "{name} is placed by a Qt layout; its geometry is approximated from the layout's rect "
    "(equal split, size hints and stretch not modelled)"
)
STYLESHEET_WARNING = colors.STYLESHEET_WARNING
TOOLBOX_WARNING = "{name}: QToolBox pages are drawn as tabs, not as a stack of page buttons"
TAB_POSITION_WARNING = "{name}: tabPosition {position} is drawn {drawn}"
CLIPPED_WARNING = "{name} lies wholly outside its parent's (or the window's) rect, which Qt clips; not drawn"
OVERHANG_WARNING = "{name} overhangs its parent's (or the window's) rect; Qt clips the part outside"
MENU_WARNING = "{name}: menu {title!r} of the window menu bar is not drawn (the IR has no menu bar); its actions {actions} are lost"
STATUSBAR_WARNING = "{name}: the window status bar is not drawn (the IR has no status bar)"
COMBO_ITEMS_WARNING = "{name}: a plain QComboBox has no channel in caQtDM; choosing an item writes nothing"
COMBO_CURRENT_WARNING = (
    "{name}: Qt shows the item {text!r} (currentIndex {index}); pv-enum-combobox has no current-item prop, "
    "so the box shows its first item {first!r} until an item is chosen"
)
TOOLBOX_FRAME_WARNING = (
    "{name}: Qt draws {frame} round the QToolBox pages; the tabs node has no frame prop and draws "
    "a 1 px white edge round them"
)
VALIGN_WARNING = (
    "{name}: a {cls} draws its text from the top; the {target} has no vertical alignment, so it is not "
    "carried and the text is centred vertically"
)
TEXT_FRAME_WARNING = "{name}: the {cls} frame ({shape}, {shadow}) is not drawn; the {target} has no frame"
UNRESOLVED_MACRO_WARNING = "{name}: macro $({macro}) is not defined by the enclosing caFrame; left as text"
# Page switching (:func:`_plan_pages`, :func:`_emit_pages`, :func:`_page_targets`).
PAGE_INDEX_WARNING = (
    "{name}: the connection {connection} is not carried: caQtDM ignores the index a caDoubleTabWidget's "
    "setCurrentIndex is given, so it switches nothing"
)
PAGE_GRID_WARNING = (
    "{name}: the connection {connection} is not carried: the pages of {receiver} are not named "
    "Page_<row>_<col> on a full grid, so no row or column can be selected"
)
PAGE_NEVER_WARNING = "{name}: caCalc eventSignal {signal} never emits, so its connection {connection} selects no page"
PAGE_SECOND_CALC_WARNING = (
    "{name}: the connection {connection} is not carried: the page of {receiver} already follows caCalc {first}"
)
PAGE_SECOND_TARGET_WARNING = (
    "{name}: the connection {connection} is not carried: {name} already switches the page of {first}, "
    "and a widget here switches one container"
)
PAGE_SENDER_WARNING = "{name}: the connection {connection} is not carried: {name} is not converted to a page switch"
PAGE_TARGET_WARNING = (
    "{name}: the connection {connection} is not carried: {receiver} is not converted to a multi-page container"
)
PAGE_DROPPED_WARNING = "{name}: its page switch of {receiver} is not carried, since {receiver} is not drawn"
PAGE_NOT_COMPUTED_WARNING = (
    "{name}: page switch {connection} is not carried: nothing here computes {address}; the container opens on "
    "its current page and this calc never switches it"
)
PAGE_OPEN_ONLY_WARNING = (
    "{name}: page switch {connection} is carried at open only: the container opens on page {page}, the calc's "
    "initial value, as in caQtDM; nothing here computes {address}, so this calc never switches it afterwards"
)
#: An ``internal://`` channel whose behaviour is not carried, with that reason.
INTERNAL_NOT_CARRIED_WARNING = "caQtDM channel {text!r} of the internal plugin is a local channel here: {why}"
#: Why, for a name no genSoftPV defines and for a field of one that does.
INTERNAL_UNDEFINED_REASON = "no genSoftPV on this screen defines it, so it has no value until a widget writes one"
INTERNAL_FIELD_REASON = (
    "its field {field} (an alarm limit or record field of the internal plugin) is not carried, so it has no value "
    "until a widget writes one"
)

# Window chrome: no node, and nothing below it is lowered.
_CHROME_CLASSES = frozenset({"QMenuBar", "QMenu", "QStatusBar"})
# QMainWindow children around the central widget (no node of their own is assumed here).
_SIDE_CLASSES = frozenset({"QToolBar", "QDockWidget"})
# The plain Qt classes whose strings caQtDM runs through its macro substitution.
_MACRO_QT_CLASSES = frozenset({"QTabWidget", "QGroupBox", "QTextBrowser"})
# IR types whose node writes its channel; a delegated widget of one is recorded in ctx.writers.
# waveform-table is for delegated caQtDM IR only: its registry entry maps no Qt class, so an EDM/PyDM
# PyDMWaveformTable never resolves to it.
_WRITER_TYPES = frozenset(
    {
        "macro-chooser",
        "pv-button",
        "pv-checkbox",
        "pv-enum-combobox",
        "pv-radio-group",
        "pv-scrollbar",
        "pv-slider",
        "pv-spinbox",
        "pv-text-input",
        "pv-toggle",
        "waveform-table",
    }
)
_FAMILIES = (
    text,
    inputs,
    indicators,
    graphics,
    buttons,
    navigation,
    include,
    plots,
    softpv,
    macro_chooser,
    window,
    tables,
    images,
    misc_displays,
)

# caQtDM's own macro form: $(NAME) or $(NAME=default). The regex form $(NAME{...}) does not match.
_CAQTDM_MACRO_RE = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)(?:=([^()]*))?\)")
_INTERNAL_PREFIX = "internal://"


@dataclass
class Context:
    """State shared by the orchestrator, the lowerers and the post-lowering steps."""

    screen: CaScreen
    soft: dict[str, str] = field(default_factory=dict)
    frame_macros: dict[int, dict[str, str]] = field(default_factory=dict)
    soft_computed: set[str] = field(default_factory=set)
    soft_uncarried: set[str] = field(default_factory=set)
    # Soft channels shown with their value but not trusted to unlock a writer (:mod:`guards`).
    soft_display_only: set[str] = field(default_factory=set)
    nodes: dict[int, SourceNode] = field(default_factory=dict)
    parent: dict[int, CaWidget] = field(default_factory=dict)
    writers: dict[int, str | None] = field(default_factory=dict)
    # id(CaWidget) -> every address a writer with more than one write channel writes (a live-image's ROI
    # write channels). Additive beside ``writers``: :mod:`guards` guards
    # a widget found in either and checks every address in both.
    multi_writers: dict[int, list[str]] = field(default_factory=dict)
    uncarried_hide: set[int] = field(default_factory=set)
    # id(SourceNode) of a wmSignalPropagator -> its warnings about window commands that are not carried;
    # :func:`_clip` keeps them when the propagator lies outside the window.
    lost_commands: dict[int, list[str]] = field(default_factory=dict)
    # id(CaWidget) of a widget whose hide rule is carried for display only (it reads such a channel).
    display_only_hide: set[int] = field(default_factory=set)
    # Strings the frame-macro pre-pass left with a macro the enclosing caFrame does not define:
    # :meth:`channel` keeps them as written, so the macro never becomes a screen macro.
    frame_unresolved: set[str] = field(default_factory=set)
    # id(CaWidget) -> warnings the pre-pass raised for it; attached to its node once lowered.
    frame_warnings: dict[int, list[str]] = field(default_factory=dict)
    # The directory of the converted file (an include resolves its file against it).
    source_dir: Path | None = None
    # The converted .ui file.
    source_file: Path | None = None
    # Stylesheet declarations some node carries: (id(owner), rule index, selector, css key).
    style_carried: set[tuple[int, int, str, str]] = field(default_factory=set)
    # id(SourceNode) of a push button -> the border its .ui stylesheet sets (:func:`colors.button_frames`).
    sheet_borders: dict[int, dict[str, Any]] = field(default_factory=dict)
    # Page switching (:func:`_plan_pages`, :func:`_emit_pages`).
    # Names of the caCalcs whose every emitSignal connection is carried as a pageChannel.
    signal_carried: set[str] = field(default_factory=set)
    # The page-switch connections decided before lowering, in file order.
    page_links: list[_PageLink] = field(default_factory=list)
    # id(CaConnection) of every connection the page step carried or warned for.
    page_handled: set[int] = field(default_factory=set)
    # (the widget whose node takes it, the warning) raised before lowering.
    page_notes: list[tuple[CaWidget, str]] = field(default_factory=list)
    # id(CaWidget) of every container whose page a selectsPage or pageChannel switches.
    switched: set[int] = field(default_factory=set)
    # id(CaWidget) of a container a first-change caCalc sets once at open -> that page (the only one caQtDM
    # shows); it is not in ``switched``.
    first_pages: dict[int, int] = field(default_factory=dict)
    # id(sender CaWidget) -> the container its selectsPage switches.
    page_senders: dict[int, CaWidget] = field(default_factory=dict)
    # (sender node, target node, sender label, target label) for the post-build target pass.
    page_targets: list[tuple[SourceNode, SourceNode, str, str]] = field(default_factory=list)
    # caReplaceMacro (:func:`macro_chooser.plan`).
    # id(chooser CaWidget) -> registry prop (caNameChannel, caValueChannel, caIndexChannel) -> its sender.
    macro_slots: dict[int, dict[str, CaWidget]] = field(default_factory=dict)
    # id(sender CaWidget) -> the loc:// channel a sender without a channel of its own writes.
    macro_senders: dict[int, str] = field(default_factory=dict)
    # id(CaConnection) of every connection a chooser carries (the guards do not warn for it).
    macro_handled: set[int] = field(default_factory=set)
    # id(CaWidget) of every writer whose action is a reload (a macro chooser, a button carrying a
    # propagator's reloadwindow): guarded even without an address.
    reload_writers: set[int] = field(default_factory=set)
    # id(CaConnection) of every wmSignalPropagator connection :func:`window.run` carried or warned for.
    window_handled: set[int] = field(default_factory=set)
    # Warnings of the guards no widget's node takes: they go on the screen.
    screen_warnings: list[str] = field(default_factory=list)
    # loc://<name>?type=<type>&init=<value> declarations for the screen's localChannels.
    local_channels: list[str] = field(default_factory=list)
    # internal:// variable a genSoftPV defines -> why its behaviour is not carried, or None (:mod:`softpv`).
    internal: dict[str, str | None] = field(default_factory=dict)

    def channel(self, text: str, warnings: list[str]) -> str:
        """Turn caQtDM channel text into an address; the only way a lowerer or step does so.

        Macro normalisation, then :func:`channel_address`, then soft-channel resolution for text
        with no plugin prefix. ``internal://name`` becomes the local channel ``loc://name``, never a
        control-system address; a ``genSoftPV`` declares it in ``localChannels``, and a name none defines,
        a field of one, or one whose generator is not carried warns with why. Warnings are appended
        to ``warnings``.
        """
        if text in self.frame_unresolved:
            normalized = text
        else:
            normalized, found = normalize_text(text)
            warnings.extend(found)
        stripped = normalized.strip()
        if stripped.startswith(_INTERNAL_PREFIX):
            name = stripped[len(_INTERNAL_PREFIX) :]
            why = self._internal_reason(name)
            if why is not None:
                warnings.append(INTERNAL_NOT_CARRIED_WARNING.format(text=stripped, why=why))
            return f"loc://{name}"
        if not SCHEME_RE.match(stripped) and stripped in self.soft:
            return self.soft[stripped]
        address, found = channel_address(normalized)
        warnings.extend(found)
        return address

    def _internal_reason(self, name: str) -> str | None:
        """Why the ``internal://`` channel ``name`` is not carried as caQtDM runs it, or None."""
        if name in self.internal:
            return self.internal[name]
        base, dot, tail = name.rpartition(".")
        if dot and base in self.internal:
            return INTERNAL_FIELD_REASON.format(field=tail)
        return INTERNAL_UNDEFINED_REASON


def caqtdm_file_to_ir(
    input_path: str | Path,
    *,
    registry: RegistryClient | None = None,
    confine_file_refs: bool = False,
    display_roots: SearchPaths = None,
) -> ScreenIR:
    """Parse a caQtDM ``.ui`` file and build its Screen IR.

    Raises :class:`~pydmconverter.caqtdm.parser.CaqtdmParseError` for malformed XML only; any
    other problem is a warning on its node or a placeholder. ``confine_file_refs`` is passed to
    the ``.ui`` front-end for delegated widgets. ``metadata.source.sourceFile`` is the file's path
    relative to the first of ``display_roots`` (default: ``PYDMCONVERTER_DISPLAY_ROOTS``) that holds
    it, else its name: the viewer fills caQtDM's file macros from it.
    """
    path = Path(input_path)
    screen = parse_caqtdm_ui(path)
    source_file = path_below_root(path, resolve_display_roots(display_roots)) or path.name
    # Every identifier in the file: a generated macro name never takes one of them.
    reserved = set(_IDENTIFIER_RE.findall(path.read_text(encoding="utf-8", errors="replace")))
    with macro_scope(reserved) as scope:
        return _screen_to_ir(path, screen, registry or VendoredRegistry(), confine_file_refs, source_file, scope)


_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _screen_to_ir(
    path: Path,
    screen: CaScreen,
    registry: RegistryClient,
    confine_file_refs: bool,
    source_file: str,
    scope: MacroScope,
) -> ScreenIR:
    ctx = Context(screen=screen, source_dir=path.parent, source_file=path)
    _frame_macro_pass(screen.root, {}, ctx)
    _plan_pages(screen, ctx)
    softpv.collect(screen, ctx)
    macro_chooser.plan(screen, ctx)
    lowering = _Lowering(ctx, registry, path.parent, confine_file_refs)
    body = _window_body(screen.root)
    top_level = lowering.lower_children(body)
    _emit_pages(ctx)
    visibility.run(ctx)
    colors.run(ctx)

    root = screen.root
    raw_title = root.props.get("Title")
    if not isinstance(raw_title, str) or not raw_title.strip():
        raw_title = path.stem
    title, warnings = normalize_text(raw_title)
    background = _screen_background(root, body, ctx)
    colors.run_stylesheets(ctx, warnings, ctx.style_carried)
    _qt_items(ctx)
    _widget_frames(ctx)
    warnings.extend(_chrome_warnings(root))
    window.run(ctx)
    guards.run(ctx)
    warnings.extend(ctx.screen_warnings)
    _reasons(ctx, registry)
    hover.run(ctx)
    colors.button_frames(ctx)
    _frames(top_level)
    _absolute(top_level, 0, 0)
    # The canvas is the .ui window; Qt clips every child to its parent and the window.
    size = (root.geometry[2], root.geometry[3]) if root.geometry else (None, None)
    canvas = (0, 0, root.geometry[2], root.geometry[3]) if root.geometry else None
    widget_labels = {id(widget): widget.label for widget in _walk(root)}
    labels = {id(node): widget_labels[key] for key, node in ctx.nodes.items() if key in widget_labels}
    _clip(top_level, canvas, warnings, labels, ctx.lost_commands)
    shell_only = _shell_only_macros(top_level)
    # caQtDM leaves a macro it has no value for as written: every name defaults to itself;
    # a hosted built-in or a derived regex macro takes the default its text gave it.
    referenced = _referenced_macros(top_level) | set(_IR_MACRO_RE.findall(title))
    carried = {name: decl for name, decl in scope.declarations.items() if name in referenced}
    macro_defaults = unresolved_macro_defaults(
        (_referenced_macros(top_level) | shell_only | scope.referenced(carried)) - set(carried)
    )
    macro_defaults.update({name: decl.default or "" for name, decl in sorted(carried.items())})
    ir = IRBuilder(registry).build_screen(
        screen_id=path.stem,
        title=title,
        source_type=SOURCE_TYPE,
        size=size,
        top_level=top_level,
        background=background,
        warnings=warnings or None,
        grow_to_fit=root.geometry is None,
        macro_defaults=macro_defaults,
        literal_braces=False,
        source_file=source_file,
        # caQtDM draws every window in Qt's light palette whatever the desktop theme.
        color_mode="light",
        local_channels=ctx.local_channels,
    )
    ir.macros = [
        macro.model_copy(
            update={"host_value": carried[macro.name].host_value, "derived_from": carried[macro.name].derived_from}
        )
        if macro.name in carried
        else macro
        for macro in ir.macros
    ]
    # The registry strips pva:// from scalar channels; caQtDM's epics4:// means PV Access.
    keep_pv_access(ir.root.children, top_level, registry)
    _placeholder_labels(ir.root.children, top_level)
    _page_targets(ir.root.children, top_level, ctx)
    return ir


# --------------------------------------------------------------------------
# Frame macros
# --------------------------------------------------------------------------
def _frame_macro_pass(widget: CaWidget, macros: dict[str, str], ctx: Context) -> None:
    """Record and substitute the caFrame macro map in force for every widget below ``widget``."""
    if id(widget) not in ctx.frame_macros:
        ctx.frame_macros[id(widget)] = macros
    for child in widget.children:
        ctx.parent[id(child)] = widget
        ctx.frame_macros[id(child)] = macros
        if macros and child.cls != "caCalc":
            label = child.label
            child.props = {
                key: _substitute_value(value, macros, label, ctx, ctx.frame_warnings.setdefault(id(child), []))
                for key, value in child.props.items()
            }
        inner = macros
        if child.cls == "caFrame":
            defined = parse_macro_definitions(
                child.props.get("macro") if isinstance(child.props.get("macro"), str) else None
            )
            if defined:
                inner = defined
        _frame_macro_pass(child, inner, ctx)


def _substitute_value(value: Any, macros: dict[str, str], label: str, ctx: Context, warnings: list[str]) -> Any:
    if isinstance(value, list):
        return [_substitute_value(item, macros, label, ctx, warnings) for item in value]
    if not isinstance(value, str):
        return value
    return _substitute(value, macros, label, ctx, warnings)


def _substitute(text: str, macros: dict[str, str], label: str, ctx: Context, warnings: list[str]) -> str:
    """Substitute a non-empty caFrame map into ``text`` as caQtDM does.

    A defined name takes its value (in IR form, so a screen macro inside it still declares);
    an undefined ``$(K=default)`` takes ``default``; any other macro stays as written with a
    warning, and the resulting string is remembered so it is never normalised into a screen macro.
    """
    unresolved = False

    def replace(match: re.Match[str]) -> str:
        nonlocal unresolved
        name, default = match.group(1), match.group(2)
        if name in macros:
            return normalize_text(macros[name])[0]
        if default is not None:
            return default
        if name.startswith("CAQTDM_INTERNAL_"):
            return match.group(0)  # a built-in; normalize_text warns about it later
        unresolved = True
        message = UNRESOLVED_MACRO_WARNING.format(name=label, macro=name)
        if message not in warnings:
            warnings.append(message)
        return match.group(0)

    result = _CAQTDM_MACRO_RE.sub(replace, text)
    if unresolved:
        ctx.frame_unresolved.add(result)
    return result


def _apply_qt_macros(node: SourceNode, macros: dict[str, str], label: str, ctx: Context) -> None:
    """caQtDM's substitution for a delegated ``QTabWidget``/``QGroupBox``/``QTextBrowser`` node."""

    def convert(value: Any) -> Any:
        if isinstance(value, list):
            return [convert(item) for item in value]
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        if not isinstance(value, str):
            return value
        if macros:
            return _substitute(value, macros, label, ctx, node.warnings)
        converted, found = normalize_text(value)
        for message in found:
            _note(node, message)
        return converted

    node.qt_props = {key: convert(value) for key, value in node.qt_props.items()}
    node.raw_props = {key: convert(value) for key, value in node.raw_props.items()}


# --------------------------------------------------------------------------
# Lowering
# --------------------------------------------------------------------------
def _window_body(root: CaWidget) -> CaWidget:
    """The widget whose children are the screen's top level: a QMainWindow's central widget."""
    if root.cls == "QMainWindow":
        # Qt's central widget can have any name (``centralwidget``, ``centralWidget``): it is the
        # window's child widget that is not window chrome, a tool bar or a dock widget
        # (QMainWindow::setCentralWidget; uic writes it as the form's plain child widget).
        for child in root.children:
            if child.cls not in _CHROME_CLASSES and child.cls not in _SIDE_CLASSES:
                return child
    return root


class _Lowering:
    def __init__(self, ctx: Context, registry: RegistryClient, source_dir: Path, confine_file_refs: bool) -> None:
        self.ctx = ctx
        self.registry = registry
        self.source_dir = source_dir
        self.confine_file_refs = confine_file_refs
        self.lowerers: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {}
        for family in _FAMILIES:
            self.lowerers.update(family.LOWERERS)

    def lower_children(self, widget: CaWidget) -> list[SourceNode]:
        nodes: list[SourceNode] = []
        for child in widget.children:
            if child.cls in _CHROME_CLASSES:
                continue
            nodes.extend(self._lower(child))
        return nodes

    def _lower(self, widget: CaWidget) -> list[SourceNode]:
        """Lower one widget and its subtree; one widget's failure costs that widget only."""
        delegated = False
        try:
            if widget.cls in self.lowerers:
                node = self.lowerers[widget.cls](widget, self.ctx)
                nodes = [] if node is None else [node]
            elif widget.cls in CAQTDM_CLASSES:
                nodes = [self._placeholder(widget)]
            else:
                nodes = self._delegate(widget)
                delegated = True
        except Exception as exc:  # one bad widget must not abort the screen
            logger.warning(
                "caQtDM %s %r failed to convert; emitting a placeholder", widget.cls, widget.name, exc_info=True
            )
            nodes = [self._placeholder(widget, conversion_failure(f"{widget.cls} {widget.name!r}", exc))]
            delegated = False

        children = self.lower_children(widget)
        if not nodes:
            return children  # no node of its own: its children take its place
        label = widget.label
        if widget.geometry is None:
            message = LAYOUT_WARNING.format(name=label)
        elif widget.in_layout:
            message = LAYOUT_APPROX_WARNING.format(name=label)
        else:
            message = None
        if message is not None:
            _note(nodes[0], message)
        if delegated and len(nodes) == 1:
            children = _container_style(widget, nodes[0], self.ctx) + children
        for message in self.ctx.frame_warnings.get(id(widget), []):
            _note(nodes[0], message)
        self.ctx.nodes[id(widget)] = nodes[0]
        if len(nodes) == 1:
            nodes[0].children.extend(children)
        return nodes

    def _placeholder(self, widget: CaWidget, reason: str | None = None) -> SourceNode:
        return SourceNode(
            qt_class=None,
            geometry=widget.geometry or (0, 0, 0, 0),
            raw_class=widget.cls,
            raw_props=dict(widget.props),
            placeholder_reason=reason,
        )

    def _delegate(self, widget: CaWidget) -> list[SourceNode]:
        nodes = widget_to_source(widget.element, self.source_dir, confine_file_refs=self.confine_file_refs)
        if len(nodes) == 1 and widget.geometry is not None:
            # A layout-placed widget or a page has a rect the parser computed; the .ui front-end
            # read none (or, for a QToolBox page, one that is not where the page is drawn).
            label = widget.element.get("name") or widget.cls
            nodes[0].geometry = widget.geometry
            stale = LAYOUT_WARNING.format(name=label)
            nodes[0].warnings = [w for w in nodes[0].warnings if w != stale]
        if len(nodes) == 1 and widget.cls == "QFrame" and nodes[0].qt_class == "QFrame":
            props = widget.props
            nodes[0].registry_id = "frame"
            nodes[0].qt_props.update(
                graphics.frame_qt_props(
                    shape=props.get("frameShape"),
                    shadow=props.get("frameShadow"),
                    line_width=props.get("lineWidth"),
                    mid_line_width=props.get("midLineWidth"),
                )
            )
        if len(nodes) == 1 and widget.cls in MULTI_PAGE_CLASSES:
            _pages(widget, nodes[0])
        if widget.cls in _MACRO_QT_CLASSES:
            macros = self.ctx.frame_macros.get(id(widget), {})
            for node in nodes:
                _apply_qt_macros(node, macros, widget.label, self.ctx)
        if len(nodes) == 1 and nodes[0].qt_class:
            definition = self.registry.by_qt_class(nodes[0].qt_class)
            if definition is not None and definition.id in _WRITER_TYPES:
                address = nodes[0].qt_props.get("channel")
                self.ctx.writers[id(widget)] = address if isinstance(address, str) else None
        return nodes


# --------------------------------------------------------------------------
# Page switching (contract selectsPage / pageChannel)
# --------------------------------------------------------------------------
# (sender class, signal) -> the IR type whose selectsPage carries it.
_PAGE_SENDERS = {
    ("caChoice", "clicked"): "pv-radio-group",
    ("caMenu", "activated"): "pv-enum-combobox",
    ("caMessageButton", "pressClicked"): "pv-button",
    ("caMessageButton", "releaseClicked"): "pv-button",
}
# Containers whose setCurrentIndex(int) selects a page.
_INDEX_CONTAINERS = frozenset({"QTabWidget", "QStackedWidget", "QToolBox"})
# caDoubleTabWidget slots (cadoubletabwidget.h:120-122) -> axis.
_GRID_SLOTS = {"setRow": "row", "setCol": "column"}
# caCalc eventSignal (cacalc.h) -> pageChannel trigger. Never selects nothing.
_TRIGGERS = {
    "onFirstChange": "first",
    "onAnyChange": "change",
    "TriggerZeroToOne": "rise",
    "TriggerOneToZero": "fall",
}


@dataclass
class _PageLink:
    """One carried page switch: a sender (or caCalc) selecting a page of ``target`` along ``axis``."""

    sender: CaWidget
    target: CaWidget
    axis: str  # "page", "row" or "column"
    connections: list[CaConnection]


def _connection_text(connection: CaConnection) -> str:
    return f"{connection.sender}.{connection.signal} -> {connection.receiver}.{connection.slot}"


def _plan_pages(screen: CaScreen, ctx: Context) -> None:
    """Decide, before lowering, which connections switch a page (module docstring, Page switching).

    Fills ``ctx.page_links``, ``ctx.page_handled``, ``ctx.page_notes`` and ``ctx.signal_carried``
    (read by :func:`softpv.collect` to drop the eventSignal warning of a caCalc whose every
    ``emitSignal`` connection is carried).
    """
    by_name: dict[str, CaWidget] = {}
    for widget in _walk(screen.root):
        if widget.name:
            by_name.setdefault(widget.name, widget)
    by_target: dict[int, _PageLink] = {}  # a container's pageChannel link
    by_sender: dict[int, _PageLink] = {}  # a choice's, menu's or button's selectsPage link
    for connection in screen.connections:
        sender = by_name.get(connection.sender)
        target = by_name.get(connection.receiver)
        if sender is None or target is None:
            continue
        slot = connection.slot.split("(", 1)[0].strip()
        signal = connection.signal.split("(", 1)[0].strip()
        calc = sender.cls == "caCalc" and signal == "emitSignal"
        if not calc and (sender.cls, signal) not in _PAGE_SENDERS:
            continue
        if target.cls in _INDEX_CONTAINERS and slot == "setCurrentIndex":
            axis = "page"
        elif target.cls == "caDoubleTabWidget" and slot in (*_GRID_SLOTS, "setCurrentIndex"):
            axis = _GRID_SLOTS.get(slot, "page")
        else:
            continue
        ctx.page_handled.add(id(connection))
        label = sender.label
        text = _connection_text(connection)
        if target.cls == "caDoubleTabWidget" and axis == "page":
            ctx.page_notes.append((sender, PAGE_INDEX_WARNING.format(name=label, connection=text)))
            continue
        if target.cls == "caDoubleTabWidget" and graphics.double_tab_grid(target) is None:
            note = PAGE_GRID_WARNING.format(name=label, connection=text, receiver=connection.receiver)
            ctx.page_notes.append((sender, note))
            continue
        if calc:
            signal_name = str(sender.props.get("eventSignal") or "").split("::")[-1].strip() or "Never"
            if signal_name not in _TRIGGERS:
                note = PAGE_NEVER_WARNING.format(name=label, signal=signal_name, connection=text)
                ctx.page_notes.append((sender, note))
                continue
            link = by_target.get(id(target))
            if link is None:
                link = by_target[id(target)] = _PageLink(sender, target, axis, [])
                ctx.page_links.append(link)
            elif link.sender is not sender or link.axis != axis:
                first = link.sender.label
                note = PAGE_SECOND_CALC_WARNING.format(
                    name=label, connection=text, receiver=connection.receiver, first=first
                )
                ctx.page_notes.append((sender, note))
                continue
            link.connections.append(connection)
            continue
        link = by_sender.get(id(sender))
        if link is None:
            link = by_sender[id(sender)] = _PageLink(sender, target, axis, [])
            ctx.page_links.append(link)
        elif link.target is not target or link.axis != axis:
            first = link.target.label
            ctx.page_notes.append((sender, PAGE_SECOND_TARGET_WARNING.format(name=label, connection=text, first=first)))
            continue
        link.connections.append(connection)
    carried = {id(c) for link in ctx.page_links for c in link.connections}
    emitting: dict[str, list[CaConnection]] = {}
    for connection in screen.connections:
        if connection.signal.split("(", 1)[0].strip() == "emitSignal":
            emitting.setdefault(connection.sender, []).append(connection)
    for name, connections in emitting.items():
        sender = by_name.get(name)
        if sender is not None and sender.cls == "caCalc" and all(id(c) in carried for c in connections):
            ctx.signal_carried.add(name)


def _message_page(value: Any) -> int:
    """A caMessageButton message as the page caQtDM emits: ``QString::toInt``, 0 when it is not one."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip(), 10) if isinstance(value, str) else 0
    except ValueError:
        return 0


def _page_node(widget: CaWidget, ctx: Context) -> SourceNode | None:
    node = ctx.nodes.get(id(widget))
    return None if node is None or node.placeholder_reason is not None else node


def _emit_pages(ctx: Context) -> None:
    """Write each planned page switch onto the lowered nodes; reorder double-tab pages row-major."""
    for widget, message in ctx.page_notes:
        node = ctx.nodes.get(id(widget))
        if node is not None:
            _note(node, message)
    for widget in _walk(ctx.screen.root):
        if widget.cls == "caDoubleTabWidget":
            _grid_pages(widget, ctx)
    for link in ctx.page_links:
        sender, target = link.sender, link.target
        label = sender.label
        text = _connection_text(link.connections[0])
        sender_node = ctx.nodes.get(id(sender))
        target_node = _page_node(target, ctx)
        if target_node is None or not _is_tabs(target_node):
            if sender_node is not None:
                note = PAGE_TARGET_WARNING.format(name=label, connection=text, receiver=link.connections[0].receiver)
                _note(sender_node, note)
            continue
        axis = {} if link.axis == "page" else {"axis": link.axis}
        if sender.cls == "caCalc":
            source = softpv.page_source(sender)
            if source is None:
                continue
            address, signal, initial, why = source
            trigger = _TRIGGERS[signal or "Never"]
            if why is not None and trigger != "first":
                # Every other mode switches on computed values (cacalc.cpp:90-125), and nothing computes this
                # calc. onAnyChange also emits the initialValue caQtDM gives every scalar caCalc at open
                # (caqtdm_lib.cpp:1623-1626), so the container opens on that page when it names one; a rise or
                # fall never emits at open (initialValue is also its previous value, cacalc.h:116). As for a
                # first-change calc, that page is the current one for the stack guard: the converted container
                # never switches after it, and the pages caQtDM reaches later are not known (fail-closed). The
                # note goes on the caCalc, whose own warning says why; never on the container.
                page = int(initial)
                count = len(target_node.qt_props.get("tabNames") or [])
                if trigger == "change" and not axis and 0 <= page < count:
                    target_node.qt_props["activeTab"] = page
                    ctx.first_pages[id(target)] = page
                    note = PAGE_OPEN_ONLY_WARNING.format(name=label, connection=text, page=page, address=address)
                else:
                    note = PAGE_NOT_COMPUTED_WARNING.format(name=label, connection=text, address=address)
                if sender_node is not None:
                    _note(sender_node, note)
                continue
            target_node.qt_props["pageChannel"] = {
                "channel": address,
                "trigger": trigger,
                "initialValue": int(initial) if initial.is_integer() else initial,
                **axis,
            }
            if trigger == "first":
                # caQtDM gives every scalar caCalc its initialValue in the first pass, computed or not
                # (caqtdm_lib.cpp:1439, 1623-1626), and onFirstChange emits that value once and never
                # another (cacalc.cpp:83-89): the initialValue page is the only one caQtDM shows.
                ctx.first_pages[id(target)] = int(initial)
            elif softpv.unlocks_no_writer(sender):
                # The stack page guard stays, with the page the calc opens on as the current one.
                if trigger == "change" and 0 <= int(initial) < len(target.children):
                    ctx.first_pages[id(target)] = int(initial)
            else:
                ctx.switched.add(id(target))
            continue
        expected = _PAGE_SENDERS[(sender.cls, link.connections[0].signal.split("(", 1)[0].strip())]
        if sender_node is None or sender_node.placeholder_reason is not None or sender_node.registry_id != expected:
            if sender_node is not None:
                _note(sender_node, PAGE_SENDER_WARNING.format(name=label, connection=text))
            continue
        selects: dict[str, Any] = {"target": target.label, **axis}
        if sender.cls == "caMenu" and sender.props.get("labelDisplay") is True:
            selects["offset"] = 1  # the label row is item 0 of the menu (camenu.cpp)
        if sender.cls == "caMessageButton":
            signals = {c.signal.split("(", 1)[0].strip() for c in link.connections}
            # Both are emitted at press; caQtDM emits the release message second (camessagebutton.cpp:53-61).
            prop = "releaseMessage" if "releaseClicked" in signals else "pressMessage"
            selects["page"] = _message_page(sender.props.get(prop))
        sender_node.qt_props["selectsPage"] = selects
        ctx.switched.add(id(target))
        ctx.page_senders[id(sender)] = target
        ctx.page_targets.append((sender_node, target_node, label, target.label))


def _is_tabs(node: SourceNode) -> bool:
    if node.registry_id is not None:
        return node.registry_id == "tabs"
    return node.qt_class in _INDEX_CONTAINERS


def _grid_pages(widget: CaWidget, ctx: Context) -> None:
    """Put a dense double tab's page nodes in row-major order (the order its lowerer named them)."""
    grid = graphics.double_tab_grid(widget)
    node = _page_node(widget, ctx)
    if grid is None or node is None:
        return
    pages = [ctx.nodes.get(id(widget.children[index])) for index in grid[0]]
    slots = [i for i, child in enumerate(node.children) if any(child is page for page in pages)]
    if any(page is None for page in pages) or len(slots) != len(pages):
        return
    for slot, page in zip(slots, pages):
        node.children[slot] = page


def _page_targets(nodes: list[WidgetNode], sources: list[SourceNode], ctx: Context) -> None:
    """Resolve each ``selectsPage.target`` to its container's built id; drop one whose container is gone."""
    if not ctx.page_targets:
        return
    built: dict[int, WidgetNode] = {}

    def index(nodes: list[WidgetNode], sources: list[SourceNode]) -> None:
        for node, source in zip(nodes, sources):
            built[id(source)] = node
            index(node.children, source.children)

    index(nodes, sources)
    for sender, target, label, receiver in ctx.page_targets:
        node = built.get(id(sender))
        if node is None or not isinstance(node.props.get("selectsPage"), dict):
            continue
        container = built.get(id(target))
        if container is None:
            del node.props["selectsPage"]
            node.warnings = [*(node.warnings or []), PAGE_DROPPED_WARNING.format(name=label, receiver=receiver)]
            continue
        node.props["selectsPage"] = {**node.props["selectsPage"], "target": container.id}


# --------------------------------------------------------------------------
# Multi-page containers, stylesheets, absolute geometry
# --------------------------------------------------------------------------
def _pages(widget: CaWidget, node: SourceNode) -> None:
    """A delegated multi-page container's ``tabs`` props: page names, active page, header band."""
    label = widget.label
    key = "label" if widget.cls == "QToolBox" else "title"
    count = len(widget.children)
    if widget.cls == "QStackedWidget":
        names = [""] * count
    else:
        names = []
        for index, page in enumerate(widget.children):
            title = page.attributes.get(key)
            names.append(title if isinstance(title, str) else f"Tab {index + 1}")
    band, vertical = page_band(widget.cls, widget.props)
    props: dict[str, Any] = {"tabHeight": band, "tabDirection": "vertical" if vertical else "horizontal"}
    if names:
        props["tabNames"] = names
        current = widget.props.get("currentIndex")
        index = int(current) if isinstance(current, (int, float)) and not isinstance(current, bool) else 0
        props["activeTab"] = max(0, min(index, count - 1))
    position = widget.props.get("tabPosition")
    if position in ("South", "East"):
        drawn = "at the left" if position == "East" else "at the top"
        node.warnings.append(TAB_POSITION_WARNING.format(name=label, position=position, drawn=drawn))
    if widget.cls == "QToolBox":
        node.warnings.append(TOOLBOX_WARNING.format(name=label))
        shape = str(widget.props.get("frameShape") or "NoFrame").split("::")[-1]
        frame = "no frame" if shape == "NoFrame" else f"a {shape} frame"
        node.warnings.append(TOOLBOX_FRAME_WARNING.format(name=label, frame=frame))
    node.qt_props.update(props)


def _own_selector(selector: str, widget: CaWidget) -> bool:
    """True when ``selector``, in ``widget``'s own stylesheet, names ``widget`` itself."""
    names = {"", "*", "QWidget", widget.cls}
    if widget.name:
        names |= {f"#{widget.name}", f"QWidget#{widget.name}", f"{widget.cls}#{widget.name}"}
    return selector in names


def _id_selector(selector: str, widget: CaWidget) -> bool:
    return bool(widget.name) and selector in {
        f"#{widget.name}",
        f"QWidget#{widget.name}",
        f"{widget.cls}#{widget.name}",
    }


def _mark(carried: set, owner: CaWidget, index: int, selector: str, declarations: dict[str, str]) -> None:
    for key in colors.BACKGROUND_KEYS:
        if key in declarations:
            carried.add((id(owner), index, selector, key))


def _screen_background(root: CaWidget, body: CaWidget, ctx: Context) -> str | None:
    """The window background from the root's and the central widget's stylesheets (later wins).

    The declarations it carries are recorded in ``ctx.style_carried``; the stylesheet pass
    (:func:`colors.run_stylesheets`) warns about the rest.
    """
    background: str | None = None
    for owner in (root, body) if body is not root else (root,):
        for index, (selectors, declarations) in enumerate(colors.sheet_rules(owner)):
            colour = colors.rule_background(declarations)
            for selector in selectors:
                if colour is None:
                    continue
                if _own_selector(selector, owner) or (owner is root and _id_selector(selector, body)):
                    background = colour
                    _mark(ctx.style_carried, owner, index, selector, declarations)
    return background


def _container_style(widget: CaWidget, node: SourceNode, ctx: Context) -> list[SourceNode]:
    """Carry a delegated container's stylesheet background; the background nodes to put first.

    The window and its central widget are the screen background (:func:`_screen_background`).
    """
    root = ctx.screen.root
    if widget is root or widget is _window_body(root):
        return []
    rules = colors.sheet_rules(widget)
    if not rules:
        return []
    extra: list[SourceNode] = []
    if widget.cls in MULTI_PAGE_CLASSES:
        for index, (selectors, declarations) in enumerate(rules):
            colour = colors.rule_background(declarations)
            for selector in selectors:
                # A rule for the pages: its last compound selector is a QWidget.
                if (
                    colour is not None
                    and selector.replace(">", " ").split()[-1:] == ["QWidget"]
                    and " " in selector.replace(">", " ").strip()
                ):
                    node.qt_props["backgroundColor"] = colour
                    _mark(ctx.style_carried, widget, index, selector, declarations)
    elif widget.cls == "QWidget" and widget.geometry is not None:
        colour = None
        for index, (selectors, declarations) in enumerate(rules):
            found = colors.rule_background(declarations)
            for selector in selectors:
                if found is not None and _own_selector(selector, widget):
                    colour = found
                    _mark(ctx.style_carried, widget, index, selector, declarations)
        if colour is not None:
            extra.append(
                SourceNode(
                    qt_class="PyDMDrawingRectangle",
                    registry_id="rectangle",
                    qt_props={"brushFill": True, "brushColor": colour, "penWidth": 0},
                    geometry=(0, 0, widget.geometry[2], widget.geometry[3]),
                    raw_class=f"{widget.cls} styleSheet background",
                )
            )
    return extra


_IR_MACRO_RE = re.compile(r"(?<!\\)\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _referenced_macros(nodes: list[SourceNode]) -> set[str]:
    """The ``${NAME}`` screen macros the nodes' props, rules and children reference."""
    found: set[str] = set()

    def scan(value: Any) -> None:
        if isinstance(value, str):
            found.update(_IR_MACRO_RE.findall(value))
        elif isinstance(value, (list, tuple)):
            for item in value:
                scan(item)
        elif isinstance(value, dict):
            for item in value.values():
                scan(item)

    for node in nodes:
        scan(node.qt_props)
        scan(node.node_props)
        for rule in node.rules:
            scan([pv for pv, _ in rule.pvs])
            scan([c for c in rule.conditions])
            scan(rule.default)
        found |= _referenced_macros(node.children)
    return found


def _qt_items(ctx: Context) -> None:
    """Plain Qt list content the ``.ui`` front-end does not read.

    A ``QComboBox``'s ``<item>`` texts become the ``pv-enum-combobox`` ``customItems`` (the
    viewer's stated-items dropdown); a ``QListWidget``'s text is placed at the top left, where
    QListView draws its first item.
    """
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None:
            continue
        if widget.cls == "QComboBox" and node.registry_id in (None, "pv-enum-combobox"):
            items = [
                text
                for item in widget.element.findall("item")
                for prop in item.findall("property")
                if prop.get("name") == "text"
                for text in [prop.findtext("string") or ""]
            ]
            if items:
                node.qt_props["customItems"] = items
            if not node.qt_props.get("channel"):
                _note(node, COMBO_ITEMS_WARNING.format(name=widget.label))
                index = _combo_index(widget.props.get("currentIndex"), len(items))
                if index:  # the viewer opens a channelless drop-down on its first item
                    _note(
                        node,
                        COMBO_CURRENT_WARNING.format(name=widget.label, text=items[index], index=index, first=items[0]),
                    )
        elif widget.cls == "QListWidget":
            node.qt_props["alignment"] = "Qt::AlignLeft|Qt::AlignTop"
        if widget.cls in _TEXT_VIEWS:
            _text_view_layout(widget, node)


# Plain Qt text views: QAbstractScrollArea subclasses that draw their text from the top inside a
# StyledPanel, Sunken frame (QAbstractScrollArea's constructor, qabstractscrollarea.cpp).
_TEXT_VIEWS = frozenset({"QTextEdit", "QTextBrowser", "QPlainTextEdit", "QListWidget"})


def _combo_index(value: Any, count: int) -> int | None:
    """The item a QComboBox shows: ``currentIndex`` (0 when unset); ``None`` with no items or -1."""
    if count == 0:
        return None
    index = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0
    return index if 0 <= index < count else None


def _widget_frames(ctx: Context) -> None:
    """Draw the ``.ui`` frame a caQtDM widget (caNumeric, a plot, ...) carries as its node's resting outline.

    A frame container (caFrame, caInclude, QFrame) has its own lowering; every other caQtDM class
    that sets a box ``frameShape`` gets the outline :func:`colors.frame_outline` states;
    a line shape (HLine, VLine), which no outline draws, still warns. A class whose own stylesheet
    sets a border (:func:`_sheet_border_replaces_frame`) draws no ``.ui`` frame in caQtDM, so none is drawn.
    """
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or widget.cls not in CAQTDM_CLASSES:
            continue
        if widget.cls in ("caFrame", "caInclude") or node.registry_id == "frame":
            continue
        if _sheet_border_replaces_frame(widget):
            continue
        shape = str(widget.props.get("frameShape") or "NoFrame").split("::")[-1]
        if shape == "NoFrame" or colors.qt_key(node, "shape") is not None:
            continue
        shadow = str(widget.props.get("frameShadow") or "Plain").split("::")[-1]
        width = widget.props.get("lineWidth")
        label = widget.label
        target = node.registry_id or node.qt_class or "node"
        if _states_frame(widget, node, shape, shadow):
            continue
        drawn_as = shadow + (f", {width} px" if isinstance(width, int) else "")
        _note(node, TEXT_FRAME_WARNING.format(name=label, cls=widget.cls, shape=shape, shadow=drawn_as, target=target))


def _text_view_layout(widget: CaWidget, node: SourceNode) -> None:
    """A text view's top alignment, stated where its node carries one and warned where not,
    and the warning for its lost frame."""
    label = widget.label
    target = node.registry_id or node.qt_class or "node"
    if _has_text(widget, node):
        key = colors.qt_key(node, "verticalAlign")
        if key is None:
            _note(node, VALIGN_WARNING.format(name=label, cls=widget.cls, target=target))
        else:
            node.qt_props[key] = "top"
    shape = str(widget.props.get("frameShape") or "StyledPanel").split("::")[-1]
    if shape != "NoFrame" and colors.qt_key(node, "shape") is None:
        shadow = str(widget.props.get("frameShadow") or "Sunken").split("::")[-1]
        if _states_frame(widget, node, shape, shadow):
            return
        _note(node, TEXT_FRAME_WARNING.format(name=label, cls=widget.cls, shape=shape, shadow=shadow, target=target))


# The outline a node states of its own: a readout's or caLabel's (``text._outline``, as Qt props) or a push
# button's (``colors.button_frames``, as node props).
_OWN_OUTLINE_KEYS = ("outlineColor", "outlineWidth", "caOutlineColor", "caOutlineWidth")


def _sheet_border_replaces_frame(widget: CaWidget) -> bool:
    """Whether caQtDM gives ``widget`` a stylesheet border, which Qt draws instead of the QFrame frame: with a
    border style that is not native, QStyleSheetStyle skips CE_ShapedFrame (qstylesheetstyle.cpp:4481-4491,
    ``hasNativeBorder`` :523-526, Qt 6.5). caMultiLineString always sets ``border: Npx; border-style: solid``
    (camultilinestring.cpp:120-121, 181); caLabel sets ``border: Npx solid`` in every colour mode but Default,
    where it clears its sheet (calabel.cpp:60-66, 71, 82)."""
    if widget.cls == "caMultiLineString":
        return True
    if widget.cls == "caLabel":
        mode = _enum(widget.props.get("colorMode", widget.props.get("colMode")), colors.DEFAULT_MODES["caLabel"])
        return mode != "Default"
    return False


def _states_frame(widget: CaWidget, node: SourceNode, shape: str, shadow: str) -> bool:
    """Draw the ``.ui`` box frame as the node's resting outline; ``False`` (the caller
    warns) for a line shape. A node that already states an outline of its own keeps it and draws no frame: that
    outline is a stylesheet border caQtDM (or the ``.ui``) sets, which Qt draws instead of the QFrame frame
    (:func:`_sheet_border_replaces_frame`), so nothing is lost."""
    if any(key in node.node_props or key in node.qt_props for key in _OWN_OUTLINE_KEYS):
        return True
    return colors.frame_outline(widget, node, shape, shadow)


def _has_text(widget: CaWidget, node: SourceNode) -> bool:
    """Whether the view shows text: its items, its ``html``/``plainText``, or the text its node
    carries (a QTextBrowser ``source`` file read beside the display)."""
    if widget.cls == "QListWidget":
        return widget.element.find("item") is not None
    shown = node.qt_props.get("text")
    if isinstance(shown, str) and shown.strip():
        return True
    return any(isinstance(widget.props.get(key), str) and widget.props[key].strip() for key in ("html", "plainText"))


def _chrome_warnings(root: CaWidget) -> list[str]:
    """One warning per menu of a ``QMainWindow``'s menu bar, naming its actions, and one for a
    status bar. No registry node draws a menu or a status bar."""
    found: list[str] = []
    if root.cls != "QMainWindow":
        return found
    actions: dict[str, str] = {}
    for action in root.element.findall("action"):
        text = next((p.findtext("string") for p in action.findall("property") if p.get("name") == "text"), None)
        actions[action.get("name", "")] = text or action.get("name", "")
    for child in root.children:
        if child.cls == "QMenuBar":
            for menu in child.element.iter("widget"):
                if menu.get("class") != "QMenu":
                    continue
                title = next(
                    (p.findtext("string") for p in menu.findall("property") if p.get("name") == "title"), None
                ) or menu.get("name", "")
                names = [actions.get(a.get("name", ""), a.get("name", "")) for a in menu.findall("addaction")]
                names = [n for n in names if n and n != "separator"]
                found.append(MENU_WARNING.format(name=child.name, title=title, actions=", ".join(names) or "(none)"))
        elif child.cls == "QStatusBar":
            found.append(STATUSBAR_WARNING.format(name=child.name))
    return found


def _reasons(ctx: Context, registry: RegistryClient) -> None:
    """Every read-only node and every not-converted placeholder says why on hover.

    The lowerers and the write guards label the nodes they make read-only (:mod:`reasons`). This sweep,
    after them, labels the rest from what decided it: a node the builder will turn into an
    ``unknown-widget`` placeholder takes its placeholder reason, and a read-only node no step labelled
    takes the reasons of its "made read-only" warnings, or the ``.ui``'s own Qt ``enabled`` false.
    """
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or reasons.has(node.node_props):
            continue
        placeholder = _placeholder_reason(node, registry)
        if placeholder is not None:
            label = reasons.fallback(node.warnings, placeholder=placeholder)
        elif node.node_props.get("enabled") is False:
            label = reasons.fallback(node.warnings, ui_disabled=widget.props.get("enabled") is False)
        else:
            continue
        if label:
            reasons.add(node.node_props, label)


def _placeholder_reason(node: SourceNode, registry: RegistryClient) -> str | None:
    """The warning the builder gives ``node`` when it becomes a placeholder (``IRBuilder._build_resolved``)."""
    if node.placeholder_reason is not None:
        return node.placeholder_reason
    definition = registry.by_id(node.registry_id) if node.registry_id else None
    if definition is None and node.qt_class:
        definition = registry.by_qt_class(node.qt_class)
    return None if definition is not None else f"No registry entry for {node.original_class}; rendering placeholder"


def _placeholder_labels(nodes: list[WidgetNode], sources: list[SourceNode]) -> None:
    """Carry each placeholder's reason onto its ``unknown-widget`` node.

    The builder writes no node props on a placeholder, so the label :func:`_reasons` gave its source node
    is set here; a placeholder with none (a build failure, a node below a delegated widget) takes its
    placeholder warning, the builder's last.
    """
    for node, source in zip(nodes, sources):
        if node.type == UNKNOWN_WIDGET_TYPE and "hoverLabel" not in node.props:
            label = source.node_props.get("hoverLabel")
            if not label and node.warnings:
                label = reasons.fallback([], placeholder=node.warnings[-1])
            if label:
                node.props["hoverLabel"] = label
                node.props["hoverLabelAlways"] = True
        if node.type == UNKNOWN_WIDGET_TYPE:
            # The authored hover text and hover display stay on a placeholder (:mod:`hover`).
            for key in ("hoverText", "hoverDisplay"):
                if key in source.node_props and key not in node.props:
                    node.props[key] = source.node_props[key]
        _placeholder_labels(node.children, source.children)


# Qt frameShape -> the frame shape the spec declares (``frame.json``), as the Qt enum tail whose kebab
# form (the registry's ``qtFrameShape`` transform) is that value.
_FRAME_SHAPES = {
    "Box": "Box",
    "Panel": "Panel",
    "StyledPanel": "StyledPanel",
    "WinPanel": "WinPanel",
    "HLine": "HorizontalLine",
    "VLine": "VerticalLine",
    "NoFrame": "NoFrame",
}
_FRAME_SHADOWS = frozenset({"Plain", "Raised", "Sunken"})


def _int_prop(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _frames(nodes: list[SourceNode]) -> None:
    """Make every ``frame`` node state its shape, shadow, line widths, edge colour and fill.

    Relative geometry (before :func:`_absolute`). Qt's ``frameShape`` maps to the spec's shape (an
    absent one is Qt's default ``NoFrame``, QFrame::QFrame; the spec's default is ``panel``, so it is
    stated). Every fill the lowerers hand over (caFrame Filled, caInclude ``autoFillBackground``, a
    stylesheet or palette background; caframe.cpp:53, cainclude.cpp) is the frame's
    ``backgroundColor``, which the viewer paints over the whole box under the edge and the children.
    """
    for node in nodes:
        if node.registry_id == "frame" or (node.registry_id is None and node.qt_class == "QFrame"):
            _frame(node)
        _frames(node.children)


def _frame(node: SourceNode) -> None:
    props = node.qt_props
    qt_shape = str(props.get("frameShape") or "NoFrame").split("::")[-1]
    shape = _FRAME_SHAPES.get(qt_shape, "NoFrame")
    qt_shadow = str(props.get("frameShadow") or "Plain").split("::")[-1]
    shadow = qt_shadow if qt_shadow in _FRAME_SHADOWS else "Plain"
    width = _int_prop(props.pop(graphics.FRAME_LINE_WIDTH, None))
    mid = _int_prop(props.pop(graphics.FRAME_MID_LINE_WIDTH, None))
    colour = props.pop(graphics.FRAME_FOREGROUND, None)
    if width == 0 and not mid and shape in ("Box", "Panel"):
        shape = "NoFrame"  # a 0 px panel or box draws no edge (qDrawShadePanel/qDrawPlainRect)
    props["frameShape"] = shape
    props["frameShadow"] = shadow
    if shape == "NoFrame":
        return  # no edge: its widths and colour say nothing; a fill stays as backgroundColor
    if width is not None:
        props[graphics.FRAME_LINE_WIDTH] = max(0, width)
    if mid is not None:
        props[graphics.FRAME_MID_LINE_WIDTH] = max(0, mid)
    if isinstance(colour, str) and colour:
        props[graphics.FRAME_FOREGROUND] = colour


def _intersect(a: tuple, b: tuple) -> tuple | None:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None


def _clip(
    nodes: list[SourceNode],
    clip: tuple | None,
    parent_warnings: list[str],
    labels: dict[int, str],
    lost_commands: dict[int, list[str]],
    scrolled: bool = False,
) -> None:
    """Qt clips a widget to its parent (and the window): drop a node lying wholly outside its
    clipping rect, with a warning on its parent (the screen at the top level), and warn on one
    that overhangs it. A dropped node's ``lost_commands`` go to that parent too: caQtDM runs a
    ``wmSignalPropagator`` it does not show. Absolute geometry; a zero-size node clips nothing and is kept.

    A ``QScrollArea``'s content widget is not clipped to the scroll area: the
    viewport scrolls over it (QScrollArea::setWidget, qscrollarea.cpp), so ``scrolled`` keeps
    the content whole and its own rect is what clips its children.
    """
    kept: list[SourceNode] = []
    for node in nodes:
        x, y, width, height = node.geometry
        label = labels.get(id(node)) or node.raw_class or node.qt_class or "widget"
        scroll_area = node.qt_class == "QScrollArea" or node.registry_id == "scroll-area"
        if width <= 0 or height <= 0 or clip is None:
            kept.append(node)
            _clip(node.children, None if scrolled else clip, node.warnings, labels, lost_commands, scroll_area)
            continue
        if scrolled:
            kept.append(node)
            _clip(node.children, (x, y, width, height), node.warnings, labels, lost_commands, scroll_area)
            continue
        inside = _intersect((x, y, width, height), clip)
        if inside is None:
            parent_warnings.append(CLIPPED_WARNING.format(name=label))
            parent_warnings.extend(_dropped_commands(node, lost_commands))
            continue
        if inside != (x, y, width, height):
            node.warnings.append(OVERHANG_WARNING.format(name=label))
        kept.append(node)
        _clip(node.children, inside, node.warnings, labels, lost_commands, scroll_area)
    nodes[:] = kept


def _dropped_commands(node: SourceNode, lost_commands: dict[int, list[str]]) -> list[str]:
    found = list(lost_commands.get(id(node), []))
    for child in node.children:
        found += _dropped_commands(child, lost_commands)
    return found


def _absolute(nodes: list[SourceNode], origin_x: float, origin_y: float) -> None:
    """Shift each node by its parent's absolute origin, depth first.

    Qt (and so every lowerer) writes a child's rect relative to its parent; the Screen IR's
    geometry is absolute on the screen canvas (the runtime's ``positionStyle``
    subtracts the parent's origin). Lowerer-made children (an include's instances, a page
    background) are relative to their node too.
    """
    for node in nodes:
        x, y, width, height = node.geometry
        node.geometry = (origin_x + x, origin_y + y, width, height)
        _absolute(node.children, node.geometry[0], node.geometry[1])
