"""Phoebus Display Builder (``.bob``) -> Screen IR orchestrator.

:func:`bob_file_to_ir` wires the ``.bob`` front-end modules together, mirroring
``pydmconverter/edm/ir_adapter.py``:

1. :func:`~pydmconverter.bob.parser.parse_bob` the file and construct the
   :class:`~pydmconverter.ir.builder.IRBuilder` *before* lowering, so formulas interned
   here are numbered ahead of any ``calc://`` hoisting in the builder.
2. File-wide census: the ``loc://`` writer census (sole-writer check of the loc-formula
   matcher) and the hidden local-PV declarers, which become the first root children.
3. Per widget, in document order: the class/prop/defaults/size tables of
   :mod:`~pydmconverter.bob.bob_qt` with value coercion, group geometry, formula PVs,
   rules, the two tier-0 script matchers (alarm boilerplate, then loc-formula), actions
   and the ``meta.comment`` carry-over.
4. Readers of every loc-formula target (widget channels, rule PVs, trace channels) are
   retargeted to ``formula://<name>``; a formula nobody reads warns.
5. ``build_screen``, declaring no macros. The display ``<macros>`` were substituted by
   the parser (they win over what the display is handed, as in Phoebus); a reference no
   macro sets stays as written, as Phoebus shows it.

Nothing raises on unmapped input: every problem is a warning on the node of the widget
it concerns.
"""

from __future__ import annotations

import dataclasses
import logging
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydmconverter.bob.actions import (
    ActionContext,
    action_button_label,
    display_macros,
    lower_actions,
)
from pydmconverter.bob.bob_qt import (
    ALARM_BORDER_TYPES,
    BOB_DEFAULTS,
    BOOL_BUTTON_MODE,
    DISPLAY_BACKGROUND_DEFAULT,
    DISPLAY_DEFAULT_SIZE,
    EMBED_RESIZE,
    PHOEBUS_DEFAULT_FAMILY,
    READBACK_COPY,
    TRANSPARENT_BG_RULE_TYPES,
    WRITER_TYPES,
    default_font_size,
    default_size,
    qt_class_for,
    qt_prop_for,
    rule_coercion,
)
from pydmconverter.bob.coercion import (
    BUILTIN_NAMED_COLORS,
    RGBA,
    alignment,
    color_name_of,
    font_face,
    font_size,
    load_color_def,
    points,
)
from pydmconverter.colors import ColorContext, SchemeLike, named_color
from pydmconverter.pairing import NamedColor, pair_text_colors
from pydmconverter.bob.formula_pv import _PV_REF_RE, lower_formula_pv
from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, file_reference, has_macro, replace_macros, screen_file
from pydmconverter.bob.groups import child_geometry, group_frame, group_node
from pydmconverter.bob.local_pv import local_pv_key, plan_declarers, rewrite_local_pv
from pydmconverter.bob.meta import build_meta
from pydmconverter.bob.multistate import led_states
from pydmconverter.bob.navtabs import navtab_pages, navtab_props
from pydmconverter.bob.parser import BobDisplay, BobRule, BobWidget, handed_macros, parse_bob, prop_text
from pydmconverter.bob.rules import RuleContext, coerce_value, is_true, lower_rule
from pydmconverter.bob.scripts import ScriptFileContext, build_writer_census, match_alarm_boilerplate, match_loc_formula
from pydmconverter.bob.stripchart import DEFAULT_SPAN_S, STRIPCHART_HISTORY_WARNING, time_span, trace_type
from pydmconverter.bob.symbols import image_symbol, symbol_list, text_symbol
from pydmconverter.bob.tabs import TABS_WARNING, tab_nodes, tab_props
from pydmconverter.bob.template import template_nodes
from pydmconverter.ir.builder import IRBuilder
from pydmconverter.ir.macros import normalize_macro_syntax
from pydmconverter.ir.model import MacroDeclaration, ScreenIR
from pydmconverter.ir.registry import RegistryClient, VendoredRegistry
from pydmconverter.ir.source import RuleSpec, SourceNode, conversion_failure

__all__ = ["SOURCE_TYPE", "bob_file_to_ir"]

logger = logging.getLogger(__name__)

SOURCE_TYPE = "bob-converter"
# The named colours of the alarm severities the screen's phoebusAlarms states.
_ALARM_COLOR_NAMES = ("MINOR", "MAJOR", "INVALID", "DISCONNECTED")
NON_FINITE_WARNING = "{what} {value!r} is not a finite number; using {default!r}"
NO_READER_WARNING = "{widget}: formula {name} has no reader ({pv})"
RULE_FORMULA_WARNING = "{widget}: rule {rule!r} needs the script runtime (tier 2): formula binding {pv}"
NO_DEFAULT_WARNING = "{widget}: rule {rule!r} not lowered: its target has no static value"
TRACE_FORMULA_WARNING = "{widget}: trace {trace!r} needs the script runtime (tier 2): formula binding {pv}"
WRITER_FORMULA_WARNING = "{widget}: {type} writes its pv_name, which is a read-only formula PV: {pv}; widget dropped"

# Phoebus props consumed structurally below, never through the generic prop table.
_STRUCTURAL_PROPS = frozenset(
    {
        "x",
        "y",
        "width",
        "height",
        "pv_name",
        "transparent",
        "horizontal_alignment",
        "vertical_alignment",
        "points",
        "file",
        "macros",
        "mode",
        "on_image",
        "off_image",
        "traces",
        "y_axes",
        "font",
        "format",
        "horizontal",
        "text",
        "arrows",
        "visible",
        "show_confirm_dialog",
        "confirm_dialog",
        "confirm_message",
        "password",
        "enabled",
        "bit",
    }
)
# A group's colours, which ``_group_colours`` lowers: the fill only when not transparent.
_GROUP_COLOUR_PROPS = frozenset({"background_color", "line_color", "foreground_color"})
# (widget type, prop) pairs the prop table leaves unmapped because another module reads
# them: ``groups.group_style`` consumes a group's ``style``; ``_xyplot`` consumes an
# xyplot's ``x_axis`` and ``show_legend``. Not recorded as dropped.
_BOB_CONSUMED = frozenset(
    {
        ("group", "style"),
        ("label", "wrap_words"),
        ("label", "rotation_step"),
        ("textupdate", "wrap_words"),
        ("scaledslider", "show_scale"),
        ("label", "border_width"),
        ("label", "border_color"),
        ("textupdate", "border_width"),
        ("textupdate", "border_color"),
        ("polyline", "arrow_length"),
        ("xyplot", "x_axis"),
        ("xyplot", "show_legend"),
        ("symbol", "symbols"),
        ("symbol", "initial_index"),
        ("symbol", "array_index"),
        ("symbol", "preserve_ratio"),
        ("text-symbol", "symbols"),
        ("text-symbol", "array_index"),
        ("multi_state_led", "states"),
        ("stripchart", "start"),
        ("stripchart", "end"),
        ("stripchart", "time_range"),
        ("choice", "items"),
        ("radio", "items"),
        ("embedded", "resize"),
        ("textentry", "multi_line"),
        ("byte_monitor", "bitReverse"),
        ("byte_monitor", "labels"),
    }
)
_SYMBOL_TYPES = frozenset({"symbol", "text-symbol"})
# A formula PV that is one bit of a word: ``=bitAND(bitRightShift('W', 3), 1)``; the shift
# may be a macro, which the runtime substitutes.
_BIT_FORMULA_RE = re.compile(
    r"=\s*bitAND\(\s*bitRightShift\(\s*"
    r"""(?:pv\(\s*"(?P<dq>[^"]*)"\s*\)|pv\(\s*'(?P<sq>[^']*)'\s*\)|`(?P<bt>[^`]*)`|'(?P<q>[^']*)')"""
    r"\s*,\s*(?P<bit>\d{1,2}|\$\([A-Za-z_]\w*\)|\$\{[A-Za-z_]\w*\})\s*\)\s*,\s*1\s*\)\s*"
)
# A formula PV that is the highest alarm severity of PVs: ``=highestSeverity(`A`, `B`)``.
_HIGHEST_SEVERITY_RE = re.compile(r"=\s*highestSeverity\s*\((.*)\)\s*", re.DOTALL)
# A formula PV that is one number: ``=1.01``.
_CONSTANT_FORMULA_RE = re.compile(r"=\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*")
SYMBOL_ARRAY_INDEX_WARNING = "{widget}: array_index {index} not applied; the symbol follows the PV's whole value"
# Phoebus trace ``point_type`` -> xy-plot curve ``symbol``.
_XY_SYMBOL = {0: "none", 1: "square", 2: "circle", 3: "diamond", 4: "x", 5: "triangle"}
# Phoebus trace ``line_style`` -> Qt::PenStyle (1 solid, 2 dash, 3 dot, 4 dashdot, 5 dashdotdot).
_XY_PEN_STYLE = {0: 1, 1: 2, 2: 3, 3: 4, 4: 5}
# Phoebus's default trace name ``$(traces[N].y_pv)``: a property path no macro regex expands.
_XY_TRACE_REF = re.compile(r"\$\(traces\[(\d+)\]\.(x_pv|y_pv|name)\)")
_SHAPE_TYPES = frozenset({"rectangle", "ellipse", "polygon", "arc"})
_BUTTON_TYPES = frozenset({"action_button", "bool_button"})
_POINT_TYPES = frozenset({"polygon", "polyline"})
_PRECISION_TYPES = frozenset({"textupdate", "textentry", "spinner"})
# Types whose font is that of the text inside their LEDs: their own key (bob_qt's led entry).
_LED_TEXT_TYPES = frozenset({"led", "byte_monitor"})
# Types whose text takes the Phoebus font's family, bold and italic (the registry's fontFamily, fontBold and fontItalic).
_TEXT_FONT_TYPES = frozenset({"label", "textupdate", "textentry", "bool_button", "action_button"})
# Phoebus's vertical_alignment (ordinal or name) -> the IR's valign.
_VERTICAL_ALIGN = {"0": "top", "1": "middle", "2": "bottom", "TOP": "top", "MIDDLE": "middle", "BOTTOM": "bottom"}
# Types that draw their own border (BorderSupport) and whose border the IR states.
_BORDER_TYPES = frozenset({"label", "textupdate"})
# Types whose text wraps its words (Phoebus's wrap_words, on unless false).
_WRAP_TYPES = frozenset({"label", "textupdate"})
# A label's rotation_step (RotationStep: 1 NINETY, 2 ONEEIGHTY, 3 MINUS_NINETY) as the IR's rotation, degrees
# clockwise. LabelRepresentation applies Rotate(-angle), so NINETY turns the text a quarter counter-clockwise.
_ROTATION_STEP_DEGREES = {"1": 270, "2": 180, "3": 90}
# Kinds for props the rule-target table does not name.
_EXTRA_KINDS = {
    "show_units": "bool",
    "numBits": "number",
    "startBit": "number",
    "increment": "number",
    "limits_from_pv": "bool",
    "buttons_on_left": "bool",
    "square": "bool",
    "bar_length": "number",
    "scale_visible": "bool",
    "opposite_scale_visible": "bool",
    "log_scale": "bool",
    "show_legend": "bool",
    "show_grid": "bool",
    "items_from_pv": "bool",
    "show_led": "bool",
    "labels_from_pv": "bool",
    "rotation": "number",
    "corner_width": "number",
    "corner_height": "number",
}
# How the runtime draws a ``pv-radio-group``: a Phoebus choice is a row (or column) of
# toggle buttons that fills the widget (``ChoiceButtonRepresentation``), a radio a list
# of radio buttons at the widget's font (``RadioRepresentation``).
_CHOICE_VARIANT = {"choice": "buttons", "radio": "radio"}
# The items a new ChoiceButtonWidget or RadioWidget has: ``Messages.ComboWidget_Item`` + N.
_DEFAULT_CHOICE_ITEMS = ["Item 1", "Item 2"]
# Phoebus FormatOption ordinal (or name) -> the IR ``format`` vocabulary (default, decimal,
# exponential, engineering, compact, significant, hex, binary, string); the runtime's text
# widgets write each as Phoebus does. The sexagesimal formats have none and warn.
_FORMAT = {
    "0": "default",
    "1": "decimal",
    "2": "exponential",
    "3": "engineering",
    "4": "hex",
    "5": "compact",
    "6": "string",
    "10": "binary",
    "11": "significant",
    "DEFAULT": "default",
    "DECIMAL": "decimal",
    "EXPONENTIAL": "exponential",
    "ENGINEERING": "engineering",
    "HEX": "hex",
    "HEXADECIMAL": "hex",
    "COMPACT": "compact",
    "STRING": "string",
    "BINARY": "binary",
    "SIGNIFICANT": "significant",
}
_SEXAGESIMAL = frozenset({"7", "8", "9", "SEXAGESIMAL", "SEXAGESIMAL_HMS", "SEXAGESIMAL_DMS"})
SEXAGESIMAL_WARNING = "{widget}: sexagesimal format has no equivalent; the value shows in the PV's own format"
# Phoebus ``show_confirm_dialog`` values that ask for no dialog: the boolean false, and
# a bool_button's ConfirmDialog NONE (0). BOTH (1), PUSH (2) and RELEASE (3) ask.
_CONFIRM_OFF = frozenset({"", "false", "0", "none"})
_CONFIRM_ONE_EDGE = {"2": "push", "push": "push", "3": "release", "release": "release"}
CONFIRM_EDGE_WARNING = "{widget}: the confirmation dialog opens before every write; Phoebus asks only on {edge}"
SYSTEM_REFERENCE_WARNING = (
    "{widget}: $({name}) is no macro the runtime can set; Phoebus reads a Java system property "
    "or environment variable of that name"
)
_MACRO_WORD_RE = re.compile(r"^\w+$")
CONFIRM_RULE_WARNING = "{widget}: a rule switches the confirmation dialog; it is always asked for"
# Phoebus's built-in tooltip macros: the widget's PV name and value, its actions' text.
_TOOLTIP_PV_NAME = re.compile(r"\$\(pv_name\)|\$\{pv_name\}")
_TOOLTIP_VALUE = re.compile(r"\$\(pv_value\)|\$\{pv_value\}")
_TOOLTIP_ACTIONS = re.compile(r"\$\(actions\)|\$\{actions\}")
_TOOLTIP_BUILTIN = re.compile(r"\$[({](?:pv_name|pv_value|actions)[)}]")
# Types that are not buttons whose actions (a context menu in Phoebus) run on a click on the
# node. Not writers (a click sets the value), containers (a click on a child would run them
# too) or the xyplot (a click works the plot).
_CLICK_ACTION_TYPES = frozenset(
    {"label", "textupdate", "rectangle", "ellipse", "polygon", "polyline", "arc", "picture", "led", "byte_monitor",
     "progressbar", "meter"}
)  # fmt: skip
CLICK_ACTIONS_WARNING = (
    "{widget}: actions run on a click (Phoebus offers them in the context menu); two or more are a menu, "
    "and a write asks for confirmation"
)
ACTIONS_NOT_CARRIED_WARNING = "{widget}: actions dropped: a click on this {type} widget would also run them"
# A writing widget the runtime cannot guard as the source does becomes this read-only
# widget on the same channel: a value readout, or an LED for an on/off control.
_READ_ONLY = ("PyDMLabel", "pv-label")
_READ_ONLY_BY_TYPE = {
    "bool_button": ("PyDMSymbol", "pv-led"),
    "checkbox": ("PyDMSymbol", "pv-led"),
    "slide_button": ("PyDMSymbol", "pv-led"),
}
# Types whose ``bit`` selects the bit they show; on a writer, the bit it changes (the
# runtime writes the current word with only that bit changed). An led's bit defaults to
# -1 (the whole value); a bool_button's, checkbox's and slide_button's to 0, which
# Phoebus's writer leaves out and which reads and changes bit 0 alone, so such a writer
# carries bit 0 when the file sets none.
_BIT_TYPES = frozenset({"led", "bool_button", "checkbox", "slide_button"})
WRITE_LOCK_WARNING = "{widget}: shown read-only: the source guards its writes with {guard}, which the runtime cannot"
# The runtime changes one bit only for a ``bit`` it reads as 0 to 31, and writes nothing
# for another (a macro that substitutes to something else); a literal bit it cannot
# address has no Phoebus meaning it could keep, so that writer is shown read-only.
BIT_LOCK_WARNING = (
    "{widget}: shown read-only: its bit {bit!r} is not a number from 0 to 31 here, "
    "and the runtime would write the whole value"
)
_MAX_BIT = 31
# A rule on ``enabled`` that does not lower would leave the widget live where the source
# turns it off, so the widget is disabled outright.
ENABLED_RULE_DISABLED_WARNING = (
    "{widget}: disabled: its rule on enabled is not carried, and without it the widget would always be enabled"
)
ENABLED_SCRIPT_WARNING = (
    "{widget}: disabled: a script sets its enabled, which is not carried, and without it "
    "the widget would always be enabled"
)
# A script that sets a widget's ``enabled``: ``setPropertyValue("enabled", ...)`` or
# ``propEnabled().setValue(...)``, in Python or JavaScript.
_SETS_ENABLED_RE = re.compile(
    r"""setPropertyValue\s*\(\s*(["'])enabled\1|\bpropEnabled\s*\(\s*\)\s*\.\s*setValue\s*\("""
)
ENABLED_VALUE_WARNING = (
    "{widget}: disabled: its enabled {value!r} is not true or false here, and the runtime would leave it enabled"
)
# Phoebus ``BooleanWidgetProperty`` text, case-insensitive; empty is the default (true).
_TRUE_TEXT = frozenset({"true", "yes", "1"})
_FALSE_TEXT = frozenset({"false", "no", "0"})
ENABLED_RULE_VALUE_WARNING = "{widget}: rule {rule!r} not carried: its enabled value {value!r} is not true or false"
WRITE_ACTIONS_DROPPED_WARNING = (
    "{widget}: write actions dropped: the source guards them with {guard}, which the runtime cannot"
)
# Named colour Phoebus paints a colour prop with when the widget has no value of its own.
_RULE_COLOR_FALLBACK = {"background_color": "Background", "foreground_color": "Text"}
# Phoebus polyline ``<arrows>``: 0 NONE, 1 FROM, 2 TO, 3 BOTH.
_ARROW_START = frozenset({1, 3})
_ARROW_END = frozenset({2, 3})
# PolylineWidget's arrow_length default.
_ARROW_LENGTH = 20

Geometry = tuple[Any, Any, Any, Any]


# --------------------------------------------------------------------------
# Lowering state
# --------------------------------------------------------------------------
@dataclass
class _FormulaCtx:
    """The context :func:`lower_formula_pv` needs: the builder and a warning sink."""

    builder: IRBuilder
    warnings: list[str]

    def warn(self, message: str) -> None:
        """Record a conversion warning."""
        self.warnings.append(message)


@dataclass
class _Target:
    """A loc-formula interned from a script, awaiting its readers."""

    name: str
    pv: str
    widget: str
    node: SourceNode
    readers: int = 0


@dataclass
class _File:
    """File-wide lowering state shared by every widget."""

    builder: IRBuilder
    registry: RegistryClient
    named: dict[str, RGBA] | None
    script_ctx: ScriptFileContext
    base_dir: Path | None
    confine_file_refs: bool
    declarer_warnings: dict[str, list[str]] = field(default_factory=dict)
    targets: dict[str, _Target] = field(default_factory=dict)
    color: ColorContext | None = None
    # id(node) -> {qt prop: (source colour name, RGBA, Phoebus prop)} for the pairing pass.
    named_props: dict[int, dict[str, NamedColor]] = field(default_factory=dict)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def _number(value: object, default: Any, warn: Callable[[str], None] | None = None, what: str = "value") -> Any:
    """Leaf prop text -> number; ``default`` when absent, unparsable or not finite.

    ``nan``/``inf`` parse as floats but have no JSON form, so they fall back like text
    does; ``warn`` (when given) records that under the prop name ``what``.
    """
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        number = float(value)
    except ValueError:
        return default
    if not math.isfinite(number):
        if warn is not None:
            warn(NON_FINITE_WARNING.format(what=what, value=value.strip(), default=default))
        return default
    return int(number) if number.is_integer() else number


def _int(value: object, default: int) -> int:
    number = _number(value, default)
    return int(number) if isinstance(number, (int, float)) else default


def _dedupe(messages: list[str]) -> list[str]:
    return list(dict.fromkeys(messages))


def _raw_props(widget: BobWidget) -> dict[str, Any]:
    """Widget props as JSON-safe values for an ``unknown-widget`` ``originalProps``."""
    out: dict[str, Any] = {"name": widget.name}
    for key, value in widget.props.items():
        out[key] = ET.tostring(value, encoding="unicode").strip() if isinstance(value, ET.Element) else value
    return out


def _size(widget: BobWidget, warn: Callable[[str], None] | None = None) -> tuple[Any, Any]:
    """(width, height): a polyline's or polygon's points, else authored, else the table.

    Phoebus draws a polyline or polygon from its points, offset by x/y and not scaled to
    the authored size (``PolyBaseRepresentation.scalePoints`` starts at scale 1), so the
    box is the points' extent whatever ``<width>``/``<height>`` say. A side of 0 (a
    straight line) becomes 1: a box with no width or height draws nothing.
    """
    if widget.type in _POINT_TYPES:
        pts = points(widget.props.get("points"))
        if pts:
            return max(1, max(x for x, _y in pts)), max(1, max(y for _x, y in pts))
    default_w, default_h = default_size(widget.type)
    props = widget.props
    return _number(props.get("width"), default_w, warn, "width"), _number(
        props.get("height"), default_h, warn, "height"
    )


def _geometry(
    widget: BobWidget, parent: BobWidget | None, origin: tuple[Any, Any], warn: Callable[[str], None] | None = None
) -> Geometry:
    """Absolute geometry of ``widget``; ``origin`` is the parent's absolute origin."""
    width, height = _size(widget, warn)
    if parent is not None and parent.type == "group":
        x, y, _w, _h = child_geometry(parent, widget, origin=(origin[0], origin[1]))
        return (x, y, width, height)
    return (
        origin[0] + _number(widget.props.get("x"), 0, warn, "x"),
        origin[1] + _number(widget.props.get("y"), 0, warn, "y"),
        width,
        height,
    )


def _default_value(key: str, value: Any) -> Any:
    """A ``BOB_DEFAULTS`` value as the adapter lowers it.

    A colour default that names a Phoebus widget colour becomes the element
    ``<key><color name="..."/></key>``, so it resolves like an authored named colour
    (``color.def``, scheme role) and a parity note names the prop it colours.
    """
    if rule_coercion(key) == "color" and isinstance(value, str) and not value.startswith("#"):
        element = ET.Element(key)
        ET.SubElement(element, "color", name=value)
        return element
    return value


def _effective_props(widget: BobWidget) -> dict[str, Any]:
    """Authored props overlaid on the per-type defaults (defaults only where absent)."""
    props: dict[str, Any] = dict(widget.props)
    for key, value in BOB_DEFAULTS.get(widget.type, {}).items():
        if key not in props:
            props[key] = _default_value(key, value)
    return props


# --------------------------------------------------------------------------
# Per-widget lowering
# --------------------------------------------------------------------------
class _WidgetLowering:
    """Lowers one :class:`BobWidget` (without its children) into a :class:`SourceNode`."""

    def __init__(self, widget: BobWidget, state: _File, geometry: Geometry) -> None:
        self.widget = widget
        self.state = state
        self.geometry = geometry
        self.name = widget.name
        self.warnings: list[str] = []
        self.rule_ctx = RuleContext(
            registry=state.registry, named_colors=state.named, warnings=self.warnings, color=state.color
        )
        self.action_ctx = ActionContext(warnings=self.warnings)
        self.formula_ctx = _FormulaCtx(builder=state.builder, warnings=self.warnings)
        self.declined: list[str] = []
        self.qt_props: dict[str, Any] = {}
        self.dropped_props: list[str] = []
        self.rules: list[RuleSpec] = []
        # A rule on ``enabled`` was dropped: the widget is disabled (``_enabled``).
        self.enabled_rule_dropped = False
        # A script that is not carried sets ``enabled``: the widget is disabled (``_enabled``).
        self.enabled_script = False
        self.targets: list[tuple[str, str, str]] = []  # (key, formula name, target pv)
        self.unknown = False
        self._script_actions: list[dict] = []
        self.named_props: dict[str, NamedColor] = {}
        # IR props the runtime reads on any node (ir.source.NODE_PROPS).
        self.node_props: dict[str, Any] = {}

    # -- helpers ------------------------------------------------------------
    def warn(self, message: str) -> None:
        """Record a conversion warning."""
        self.warnings.append(message)

    def warn_number(self, message: str) -> None:
        """Record a :func:`_number` fallback under this widget's name."""
        self.warn(f"{self.name}: {message}")

    def coerce(self, kind: str, value: Any) -> Any:
        """Coerce a raw ``.bob`` value to the IR type named by ``kind``."""
        return coerce_value(kind, value, self.rule_ctx, self.name)

    def channel(self, text: str) -> str | None:
        """A PV prop value: formula PVs interned, local PVs rewritten, macros normalised."""
        raw = text.strip()
        if not raw:
            return None
        if raw.startswith("="):
            return lower_formula_pv(raw, self.formula_ctx, widget=self.name)
        return normalize_macro_syntax(rewrite_local_pv(raw, self.warn, widget=self.name))

    # -- entry ----------------------------------------------------------------
    def lower(self) -> SourceNode:
        """Lower this widget (and its children) to a ``SourceNode``."""
        widget = self.widget
        mapped = qt_class_for(widget.type)
        registry_id: str | None
        qt_class: str | None
        if widget.type == "group":
            qt_class, registry_id, group_props = group_node(widget)
            self.qt_props.update(group_props)
            if registry_id == "group":
                self.qt_props["layoutMode"] = "absolute"
            self.qt_props.update(group_frame(widget))
            self._group_colours(widget)
        elif widget.type == "navtabs":
            # A tab container whose pages embed the tab displays (navtabs.py).
            qt_class, registry_id = None, "tabs"
            self.qt_props.update(navtab_props(widget, lambda value: self.coerce("color", value), self.warn))
        elif widget.type == "template":
            # A frameless group of embedded displays, one per instance (template.py).
            qt_class, registry_id = None, "group"
            self.qt_props["layoutMode"] = "absolute"
        elif widget.type == "tabs":
            # A tab container naming its pages; tabs.py builds the props and the pages.
            qt_class, registry_id = None, "tabs"
            background = widget.props.get("background_color", _default_value("background_color", "Background"))
            self.qt_props.update(tab_props(widget, self.coerce("color", background)))
            self.warn(TABS_WARNING.format(widget=self.name))
        elif mapped is not None:
            qt_class, registry_id = mapped
        else:
            qt_class, registry_id = None, None
            self.unknown = True

        for message in self.state.declarer_warnings.pop(self.name, []):
            self.warn(message)

        guards = self._write_guards()
        bit, bad_bit = self._bit()
        if not self.unknown and (guards or bad_bit) and widget.type in WRITER_TYPES:
            qt_class, registry_id = _READ_ONLY_BY_TYPE.get(widget.type, _READ_ONLY)
            if guards:
                self.warn(WRITE_LOCK_WARNING.format(widget=self.name, guard=" and ".join(guards)))
            if bad_bit:
                self.warn(BIT_LOCK_WARNING.format(widget=self.name, bit=prop_text(widget.props.get("bit")).strip()))

        if not self.unknown and widget.type not in ("navtabs", "tabs", "template"):
            self._props(registry_id)
        if bit is not None:
            self.qt_props["bit"] = bit
        self._rules(registry_id)
        unlowered_scripts = self._scripts(registry_id)
        self.enabled_script = any(_SETS_ENABLED_RE.search(script.text or "") for script in unlowered_scripts)
        own_actions = self._guard_actions(lower_actions(widget, self.action_ctx), guards)
        actions = own_actions + self._script_actions
        if widget.type == "action_button":
            self.qt_props["text"] = action_button_label(widget)
            self.qt_props["actions"] = actions
            # Phoebus runs every action of a button only with execute_as_one; else a
            # button with two or more actions is a menu that runs the one picked.
            # A button that also carries script actions keeps running the list.
            if len(own_actions) >= 2 and not widget.actions_as_one and not self._script_actions:
                self.qt_props["actionsAsMenu"] = True
        elif own_actions and widget.type in _CLICK_ACTION_TYPES and not self.unknown:
            self._click_actions(own_actions)
            if self._script_actions:
                self.qt_props["actions"] = self._script_actions
        elif actions:
            self.qt_props["actions"] = actions
            if own_actions and not self.unknown:
                self.warn(ACTIONS_NOT_CARRIED_WARNING.format(widget=self.name, type=widget.type))

        self._confirm()
        self._enabled()
        self._hover_label()
        self._system_references()

        meta = build_meta(
            widget,
            unlowered_scripts,
            self.action_ctx.carried,
            self.declined,
            base_dir=self.state.base_dir,
            confine_file_refs=self.state.confine_file_refs,
            warn=self.warn,
        )
        if self.unknown:
            qt_class, registry_id = None, None
        return SourceNode(
            qt_class=qt_class,
            qt_props=self.qt_props,
            registry_id=registry_id,
            geometry=self.geometry,
            rules=self.rules,
            raw_class=widget.type,
            raw_props=_raw_props(widget) if self.unknown else {},
            warnings=self.warnings,
            meta=meta,
            dropped_props=self.dropped_props,
            visible=self._visible(),
            node_props=self.node_props,
        )

    def _hover_label(self) -> None:
        """An authored ``tooltip`` -> ``hoverLabel`` with ``hoverLabelAlways``.

        Phoebus shows a tooltip on every hover, so the label is marked to show in a viewer
        whose hover labels are switched off too.

        Phoebus's default tooltips (``$(actions)`` on a button, ``$(pv_name)`` and
        ``$(pv_value)`` on a PV widget) say nothing the node does not already show, so a
        tooltip made only of those is left out; ``$(pv_name)`` in other text becomes the widget's PV. A tooltip
        that shows ``$(pv_value)`` has no static equivalent and is left out too.
        """
        text = prop_text(self.widget.props.get("tooltip")).strip()
        if not text or _TOOLTIP_VALUE.search(text):
            return
        if not _TOOLTIP_BUILTIN.sub("", text).strip():
            return
        pv = prop_text(self.widget.props.get("pv_name")).strip()
        label = _TOOLTIP_PV_NAME.sub(lambda _m: pv, text)
        label = _TOOLTIP_ACTIONS.sub(lambda _m: action_button_label(self.widget), label)
        self.node_props["hoverLabel"] = normalize_macro_syntax(label)
        self.node_props["hoverLabelAlways"] = True
        if "tooltip" in self.dropped_props:
            self.dropped_props.remove("tooltip")

    def _click_actions(self, actions: list[dict]) -> None:
        """Carry the actions of a widget that is not a button as the node's click actions.

        Phoebus offers them in the widget's context menu, so the operator picks one; the
        runtime runs a node's actions on a click. Two or more stay a menu to pick from,
        and a write asks for confirmation, so a stray click never writes unasked.
        """
        self.node_props["actions"] = actions
        if len(actions) >= 2:
            self.node_props["actionsAsMenu"] = True
        if any(action.get("type") == "write_pv" for action in actions):
            self.node_props["confirmWrites"] = True
        self.warn(CLICK_ACTIONS_WARNING.format(widget=self.name))

    def _write_guards(self) -> list[str]:
        """The guards the source puts on this widget's writes that the runtime cannot keep.

        A ``password``: the runtime has no password prompt. Described for the warning.
        """
        if prop_text(self.widget.props.get("password")).strip():
            return ["a password"]
        return []

    def _bit(self) -> tuple[int | str | None, bool]:
        """The ``bit`` to carry (``None``: the whole value) and whether a writer cannot keep it.

        A macro is carried as its text for the runtime to substitute; a writer whose bit
        does not substitute to 0..31 is inert there. On a writer, no bit is bit 0 (Phoebus's default) and
        -1 (Phoebus's whole value) carries no bit; a bit above 31, another negative bit or
        text is refused.
        """
        if self.widget.type not in _BIT_TYPES:
            return None, False
        writer = self.widget.type != "led"
        text = prop_text(self.widget.props.get("bit")).strip()
        if not text:
            return (0 if writer else None), False
        if has_macro(text):
            return normalize_macro_syntax(text), False
        bit = _number(text, None)
        if not isinstance(bit, (int, float)):
            return None, writer
        bit = int(bit)  # Phoebus truncates a fractional integer property
        if not writer:
            return (bit if bit >= 0 else None), False
        if bit == -1:
            return None, False
        if 0 <= bit <= _MAX_BIT:
            return bit, False
        return None, True

    def _guard_actions(self, actions: list[dict], guards: list[str]) -> list[dict]:
        """``actions`` without the ``write_pv`` actions a guard the runtime cannot keep covers.

        The rest (opening a display, a web page) stay.
        """
        if not guards or not actions:
            return actions
        kept = [action for action in actions if action.get("type") != "write_pv"]
        if len(kept) < len(actions):
            self.warn(WRITE_ACTIONS_DROPPED_WARNING.format(widget=self.name, guard=" and ".join(guards)))
        return kept

    def _enabled(self) -> None:
        """A static ``<enabled>false</enabled>`` -> the node's ``enabled: false``.

        The runtime disables such a node: its widget writes nothing, its actions do not
        run, and it is drawn faded. A rule on ``enabled`` carries the static value as its
        default and alone decides (as ``visible`` does), so the node prop is left out then.

        An ``enabled`` that is not a literal true or false (a macro such as ``$(EN)``, or
        other text) is disabled (warned): the runtime would read it as enabled.

        A rule on ``enabled`` that is not carried, or a script that is not carried and sets
        ``enabled``, would leave the widget enabled where the source disables it, so the
        widget is disabled outright (warned). Its rules on ``enabled`` go too: the runtime
        lets a rule's output replace the node prop.
        """
        if self.enabled_rule_dropped or self.enabled_script:
            self.rules = [rule for rule in self.rules if rule.target_property != "enabled"]
            self.node_props["enabled"] = False
            if self.enabled_rule_dropped:
                self.warn(ENABLED_RULE_DISABLED_WARNING.format(widget=self.name))
            if self.enabled_script:
                self.warn(ENABLED_SCRIPT_WARNING.format(widget=self.name))
            return
        if any(rule.target_property == "enabled" for rule in self.rules):
            return
        text = prop_text(self.widget.props.get("enabled")).strip()
        if not text or text.lower() in _TRUE_TEXT:
            return
        if text.lower() not in _FALSE_TEXT:
            # A macro, or text Phoebus would refuse: the runtime disables a node only on
            # ``false``, so anything but a literal is disabled here.
            self.warn(ENABLED_VALUE_WARNING.format(widget=self.name, value=text))
        self.node_props["enabled"] = False

    def _confirm(self) -> None:
        """``show_confirm_dialog`` -> ``confirmWrites`` (and ``confirm_message`` -> ``confirmText``).

        The runtime asks before every write of the node: its click actions and its own
        widget's writes. It cannot tell a push from a release, so a bool_button that
        Phoebus confirms on one edge only is confirmed on both (warned), and a rule that
        switches the dialog leaves it always on (warned).
        """
        props = self.widget.props
        # A slide_button names the same ConfirmDialog property confirm_dialog.
        key = "confirm_dialog" if self.widget.type == "slide_button" else "show_confirm_dialog"
        raw = prop_text(props.get(key)).strip().lower()
        ruled = any(rule.prop_id == key for rule in self.widget.rules)
        if raw in _CONFIRM_OFF and not ruled:
            return
        self.node_props["confirmWrites"] = True
        message = normalize_macro_syntax(prop_text(props.get("confirm_message")).strip())
        if message:
            self.node_props["confirmText"] = message
        if ruled:
            self.warn(CONFIRM_RULE_WARNING.format(widget=self.name))
        elif raw in _CONFIRM_ONE_EDGE:
            self.warn(CONFIRM_EDGE_WARNING.format(widget=self.name, edge=_CONFIRM_ONE_EDGE[raw]))

    def _visible(self) -> bool | str | None:
        """``False`` when ``<visible>false</visible>`` is the widget's static visibility.

        A visibility written with a macro (``$(SHOW=false)``) is carried as its text
        (``${SHOW=false}``): the runtime hides the widget when the substituted text is
        ``false``, ``no`` or ``0``, as Phoebus's ``BooleanWidgetProperty`` reads it.

        A lowered ``visible`` rule already carries that value as its default, and the
        runtime ANDs the base with every rule, so the carrier is left out then: the
        rule alone decides, as in Phoebus.
        """
        value = self.widget.props.get("visible")
        if value is None or any(rule.target_property == "visible" for rule in self.rules):
            return None
        text = prop_text(value).strip()
        if has_macro(text):
            return normalize_macro_syntax(text)
        if is_true(value, self.rule_ctx, self.name):
            return None
        return False

    # -- props ----------------------------------------------------------------
    def _props(self, registry_id: str | None) -> None:
        widget = self.widget
        wtype = widget.type
        props = _effective_props(widget)

        for prop, value in props.items():
            if prop in _STRUCTURAL_PROPS or (prop == "border_alarm_sensitive" and wtype in ALARM_BORDER_TYPES):
                continue
            if wtype == "group" and prop in _GROUP_COLOUR_PROPS:
                continue
            qt_prop = qt_prop_for(wtype, prop)
            if qt_prop is None:
                if (wtype, prop) not in _BOB_CONSUMED:
                    self.dropped_props.append(prop)
                continue
            kind = _EXTRA_KINDS.get(prop) or rule_coercion(prop)
            coerced = self.coerce(kind, value)
            if coerced is not None:
                self.qt_props[qt_prop] = coerced
                if kind == "color":
                    named = color_name_of(value, self.state.named, self.state.color)
                    if named is not None:
                        self.named_props[qt_prop] = (*named, prop)

        self._pv(props)
        if wtype in _SYMBOL_TYPES:
            self._symbol(props)
        elif wtype == "multi_state_led":
            self.qt_props["states"] = led_states(
                props.get("states"),
                lambda element: self._nested_color(element, "state color"),
                lambda name, rgba: named_color(name, rgba, "state color", self.state.color),
            )
        if wtype in ALARM_BORDER_TYPES and "channel" in self.qt_props:
            self.node_props["alarmBorder"] = is_true(props.get("border_alarm_sensitive"), self.rule_ctx, self.name)
        self._text(props)
        self._font(props, registry_id)
        self._wrap_and_rotation(props)
        self._slider_scale(props)
        self._border(props)
        self._alignment(props)
        self._transparent(props)
        if self.widget.type == "rectangle":
            # RectangleRepresentation strokes inside the bounds (StrokeType.INSIDE).
            self.qt_props["strokeInside"] = True
        self._format(props)
        self._precision()
        if wtype in _POINT_TYPES:
            self._points(props)
        if "horizontal" in props and qt_prop_for(wtype, "horizontal"):
            self.qt_props["orientation"] = "horizontal" if self.coerce("bool", props["horizontal"]) else "vertical"
        if wtype == "bool_button":
            self._bool_button(props)
        elif wtype == "slide_button":
            # The switch shows no on/off text (Phoebus draws a plain slide switch).
            self.qt_props.update({"onLabel": "", "offLabel": ""})
        elif wtype == "textentry":
            # TextEntryRepresentation: a single-line field that loses the focus with an
            # edit not yet sent puts the channel's value back and writes nothing; a
            # multi-line field sends the edit.
            if not is_true(props.get("multi_line"), self.rule_ctx, self.name):
                self.qt_props["revertOnBlur"] = True
        elif wtype == "embedded":
            self._embedded(props)
        elif wtype == "picture":
            self._file_prop(props, "file", "filename")
        elif wtype == "xyplot":
            self._xyplot(props)
        elif wtype == "stripchart":
            self._stripchart(props)
        elif wtype in _CHOICE_VARIANT:
            self._choices(props)
        elif wtype == "byte_monitor":
            self._byte_monitor(props)

    def _byte_monitor(self, props: dict[str, Any]) -> None:
        """A byte monitor's bit order and its bit labels.

        Phoebus draws the highest bit first (left or top) unless ``bitReverse``; the
        runtime's ``bigEndian`` is that order. Label k names bit ``startBit + k``.
        """
        self.qt_props["byteBigEndian"] = not is_true(props.get("bitReverse"), self.rule_ctx, self.name)
        element = props.get("labels")
        if isinstance(element, ET.Element) and len(element):
            self.qt_props["byteLabels"] = [normalize_macro_syntax(text.text or "") for text in element]

    def _choices(self, props: dict[str, Any]) -> None:
        """A choice's or radio's drawing and its ``items`` (shown when the channel gives no enum labels)."""
        self.qt_props["variant"] = _CHOICE_VARIANT[self.widget.type]
        element = props.get("items")
        if isinstance(element, ET.Element):
            items = [normalize_macro_syntax(item.text or "") for item in element.findall("item")]
        else:
            items = list(_DEFAULT_CHOICE_ITEMS)
        self.qt_props["items"] = items

    def _pv(self, props: dict[str, Any]) -> None:
        qt_prop = qt_prop_for(self.widget.type, "pv_name")
        text = prop_text(props.get("pv_name"))
        if qt_prop is None or not text.strip():
            return
        if text.strip().startswith("=") and self.widget.type in WRITER_TYPES:
            # An input widget bound to a formula would send the operator's value
            # nowhere (Phoebus formula PVs are read-only). Dropped, text carried.
            self.warn(WRITER_FORMULA_WARNING.format(widget=self.name, type=self.widget.type, pv=text.strip()))
            self.declined.append(text)
            self.unknown = True
            return
        severity_of = _HIGHEST_SEVERITY_RE.fullmatch(text.strip())
        if severity_of is not None and self.widget.type == "multi_state_led":
            refs = list(_PV_REF_RE.finditer(severity_of.group(1)))
            if refs and not _PV_REF_RE.sub("", severity_of.group(1)).replace(",", "").strip():
                # The highest alarm severity of PVs, which the runtime LED reads itself.
                self.qt_props["severityChannels"] = [
                    normalize_macro_syntax(
                        rewrite_local_pv(
                            next(g for g in ref.groups() if g is not None).strip(), self.warn, widget=self.name
                        )
                    )
                    for ref in refs
                ]
                return
        bit_of = _BIT_FORMULA_RE.fullmatch(text.strip())
        if bit_of is not None and self.widget.type == "led":
            # An LED on one bit of a word, written as a formula: the word and the bit.
            pv = next(g for g in bit_of.group("dq", "sq", "bt", "q") if g is not None)
            self.qt_props[qt_prop] = normalize_macro_syntax(rewrite_local_pv(pv.strip(), self.warn, widget=self.name))
            shift = bit_of.group("bit")
            self.qt_props["bit"] = int(shift) if shift.isdigit() else normalize_macro_syntax(shift)
            return
        constant = _CONSTANT_FORMULA_RE.fullmatch(text.strip())
        if constant is not None and self.widget.type == "textupdate":
            # A formula of one number never changes: the text it shows, at the
            # widget's own precision when it sets one.
            number = float(constant.group(1))
            precision = _int(props.get("precision"), -1)
            self.qt_props["text"] = f"{number:.{precision}f}" if 0 <= precision <= 15 else constant.group(1)
            return
        channel = self.channel(text)
        if channel is None:
            # A declined formula PV: the registry schemas require a pv, so the node
            # becomes an unknown-widget and the text is carried in meta.comment.
            self.declined.append(text)
            self.unknown = True
            return
        self.qt_props[qt_prop] = channel
        copy = READBACK_COPY.get(self.widget.type)
        if copy is not None and copy[0] == qt_prop:
            self.qt_props[copy[1]] = channel

    def _nested_color(self, element: ET.Element, slot: str) -> Any:
        """A colour inside a structured prop: a scheme role for a named colour, as for a prop."""
        named = color_name_of(element, self.state.named, self.state.color)
        if named is not None:
            return named_color(*named, slot, self.state.color)
        return self.coerce("color", element)

    def _symbol(self, props: dict[str, Any]) -> None:
        """A symbol's content and the rule that picks it by the PV's value (symbols.py)."""
        channel = self.qt_props.pop("channel", None)
        texts = symbol_list(props.get("symbols"))
        index = _int(props.get("array_index"), 0)
        if index > 0:
            self.warn(SYMBOL_ARRAY_INDEX_WARNING.format(widget=self.name, index=index))
        if self.widget.type == "text-symbol":
            text, spec = text_symbol(texts, channel, "text")
            self.qt_props["text"] = text
        else:
            files: list[str | None] = []
            for raw in texts:
                file = file_reference(raw) if raw else None
                if raw and file is None:
                    self.warn(FILE_REFERENCE_WARNING.format(widget=self.name, what="symbol", reference=raw))
                files.append(file)
            start, spec = image_symbol(files, _int(props.get("initial_index"), 0), channel, "src")
            if start is not None:
                self.qt_props["filename"] = start
            if not is_true(props.get("preserve_ratio", "true"), self.rule_ctx, self.name):
                self.qt_props["stretchMode"] = "stretch"
        if spec is not None:
            self.rules.append(spec)

    def _text(self, props: dict[str, Any]) -> None:
        if self.widget.type == "action_button" or "text" not in props:
            return
        qt_prop = qt_prop_for(self.widget.type, "text")
        if qt_prop is not None:
            self.qt_props[qt_prop] = self.coerce("str", prop_text(props["text"]))

    def _font(self, props: dict[str, Any], registry_id: str | None) -> None:
        """The authored font, else Phoebus's default: the size where the IR type has one, the family on a text type."""
        font = props.get("font")
        key = "ledFontSize" if self.widget.type in _LED_TEXT_TYPES else "fontSize"
        size = font_size(font)
        definition = self.state.registry.by_id(registry_id) if registry_id is not None else None
        if size is None and definition is not None and key in definition.qt_prop_map:
            size = default_font_size(self.widget.type)
        if size is not None:
            self.qt_props[key] = size
        if self.widget.type in _TEXT_FONT_TYPES:
            family, bold, italic = font_face(font)
            self.qt_props["fontFamily"] = family or PHOEBUS_DEFAULT_FAMILY
            if bold:
                self.qt_props["fontBold"] = True
            if italic:
                self.qt_props["fontItalic"] = True

    def _wrap_and_rotation(self, props: dict[str, Any]) -> None:
        """A label's or text update's wrap_words (on unless false); a label's rotation_step."""
        if self.widget.type not in _WRAP_TYPES:
            return
        wrap = props.get("wrap_words")
        self.qt_props["wrapWords"] = True if wrap is None else is_true(wrap, self.rule_ctx, self.name)
        if self.widget.type == "label":
            degrees = _ROTATION_STEP_DEGREES.get(prop_text(props.get("rotation_step")).strip())
            if degrees is not None:
                self.qt_props["rotation"] = degrees

    def _border(self, props: dict[str, Any]) -> None:
        """A label's or text update's own border (BorderSupport: border_width, 0 by default, and border_color, Text).

        RegionBaseRepresentation draws it outside the widget, and an alarm border, when
        there is one, in its place. Only a border wider than 0 is stated.
        """
        if self.widget.type not in _BORDER_TYPES:
            return
        width = self.coerce("number", props.get("border_width"))
        if not isinstance(width, (int, float)) or width <= 0:
            return
        self.qt_props["borderWidth"] = width
        colour = props.get("border_color", _default_value("border_color", "Text"))
        self.qt_props["borderColor"] = self.coerce("color", colour)

    def _slider_scale(self, props: dict[str, Any]) -> None:
        """A scaled slider draws its scale unless show_scale is false (ScaledSliderWidget; omitted when default)."""
        if self.widget.type != "scaledslider":
            return
        shown = props.get("show_scale")
        self.qt_props["showScale"] = True if shown is None else is_true(shown, self.rule_ctx, self.name)

    def _alignment(self, props: dict[str, Any]) -> None:
        if self.widget.type in _WRAP_TYPES:
            # A label's and a text update's lines sit at the top unless vertical_alignment
            # says otherwise (LabelWidget, TextUpdateWidget: TOP by default).
            vertical = prop_text(props.get("vertical_alignment")).strip().upper()
            self.qt_props["verticalAlign"] = _VERTICAL_ALIGN.get(vertical, "top")
        if self.widget.type == "textentry" and "vertical_alignment" in props:
            # TextEntryRepresentation places the value by both alignments
            # (TextField.setAlignment); TextEntryWidget's vertical one is MIDDLE by default.
            vertical = prop_text(props.get("vertical_alignment")).strip().upper()
            self.qt_props["verticalAlign"] = _VERTICAL_ALIGN.get(vertical, "middle")
        if "horizontal_alignment" not in props and "vertical_alignment" not in props:
            return
        horizontal = prop_text(props.get("horizontal_alignment")) or "0"
        vertical = prop_text(props.get("vertical_alignment")) or None
        # A text entry's own Qt key (see BOB_TO_QT_PROP_BY_TYPE), so that the alignment
        # of a .ui line edit stays unmapped there.
        key = "entryAlignment" if self.widget.type == "textentry" else "alignment"
        self.qt_props[key] = alignment(horizontal, vertical)

    def _group_colours(self, widget: BobWidget) -> None:
        """A group's fill, frame and title colours (GroupRepresentation).

        Every style fills the group with its background_color unless it is transparent.
        The frame and a title bar are drawn in line_color, the title text in
        foreground_color. Absent colours take GroupWidget's defaults (Background, Text, Text).
        """
        props = widget.props
        if not is_true(props.get("transparent"), self.rule_ctx, self.name):
            background = props.get("background_color", _default_value("background_color", "Background"))
            self.qt_props["backgroundColor"] = self.coerce("color", background)
        line = props.get("line_color", _default_value("line_color", "Text"))
        self.qt_props["lineColor"] = self.coerce("color", line)
        foreground = props.get("foreground_color", _default_value("foreground_color", "Text"))
        self.qt_props["foregroundColor"] = self.coerce("color", foreground)

    def _transparent(self, props: dict[str, Any]) -> None:
        wtype = self.widget.type
        if wtype in _SHAPE_TYPES:
            self.qt_props["brushFill"] = not is_true(props.get("transparent"), self.rule_ctx, self.name)
        elif wtype in TRANSPARENT_BG_RULE_TYPES and is_true(props.get("transparent"), self.rule_ctx, self.name):
            self.qt_props.pop("backgroundColor", None)
        elif wtype in _BUTTON_TYPES and is_true(props.get("transparent"), self.rule_ctx, self.name):
            # Ruling 7: no painted chrome; label and press/release handlers stay.
            self.qt_props["flat"] = True
        elif wtype == "scaledslider":
            # ScaledSliderWidget is transparent unless the file says otherwise; only then
            # is it filled, in its background_color (Background unless set).
            if "transparent" not in props or is_true(props.get("transparent"), self.rule_ctx, self.name):
                self.qt_props["flat"] = True
            elif "backgroundColor" not in self.qt_props:
                self.qt_props["backgroundColor"] = self.coerce(
                    "color", _default_value("background_color", "Background")
                )

    def _format(self, props: dict[str, Any]) -> None:
        if "format" not in props or qt_prop_for(self.widget.type, "format") is None:
            return
        key = prop_text(props["format"]).strip().upper()
        if key in _SEXAGESIMAL:
            self.warn(SEXAGESIMAL_WARNING.format(widget=self.name))
        self.qt_props["displayFormat"] = _FORMAT.get(key, "default")

    def _precision(self) -> None:
        """Phoebus ``precision`` -1 means "use the PV"; 0 and up is the widget's own.

        An own precision is written with ``precisionFromPV: false``, since an IR
        ``precision`` alone means the PV's precision wins."""
        if self.widget.type not in _PRECISION_TYPES or "precision" not in self.qt_props:
            return
        value = self.qt_props["precision"]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return
        if value >= 0:
            self.qt_props["precisionFromPV"] = False
        else:
            del self.qt_props["precision"]

    def _points(self, props: dict[str, Any]) -> None:
        pts = points(props.get("points"))
        self.qt_props["points"] = [{"x": x, "y": y} for x, y in pts]
        if self.widget.type == "polygon":
            self.qt_props["closePolygon"] = True
        else:
            arrows = _int(props.get("arrows"), 0)
            self.qt_props["arrowStartPoint"] = arrows in _ARROW_START
            self.qt_props["arrowEndPoint"] = arrows in _ARROW_END
            if arrows in _ARROW_START | _ARROW_END:
                # PolylineRepresentation draws each arrow arrow_length long from its tip.
                self.qt_props["arrowLength"] = _int(props.get("arrow_length"), _ARROW_LENGTH)

    def _bool_button(self, props: dict[str, Any]) -> None:
        mode = _int(props.get("mode"), 0)
        self.qt_props.update(BOOL_BUTTON_MODE.get(mode, BOOL_BUTTON_MODE[0]))
        for prop, qt_prop in (("on_image", "onImage"), ("off_image", "offImage")):
            self._file_prop(props, prop, qt_prop)

    def _file_prop(
        self, props: dict[str, Any], prop: str, qt_prop: str, gate: Callable[[str], str | None] = file_reference
    ) -> None:
        """Set ``qt_prop`` from the file named by ``prop`` when ``gate`` passes it; else warn."""
        raw = prop_text(props.get(prop)).strip()
        if not raw:
            return
        file = gate(raw)
        if file is None:
            self.warn(FILE_REFERENCE_WARNING.format(widget=self.name, what=prop, reference=raw))
        else:
            self.qt_props[qt_prop] = file

    def _system_references(self) -> None:
        """Report a reference whose name no macro can have (``$(java.version)``): Phoebus
        reads it from a Java system property or the environment, which the runtime has not."""
        names: dict[str, None] = {}

        def note(body: str) -> str:
            name = body.split("=", 1)[0]
            if name and not _MACRO_WORD_RE.match(name):
                names.setdefault(name, None)
            return ""

        texts = [value for value in self.widget.props.values() if isinstance(value, str)]
        texts += [value for action in self.widget.actions for value in action.fields.values() if isinstance(value, str)]
        for text in texts:
            replace_macros(text, note)
        for name in names:
            self.warn(SYSTEM_REFERENCE_WARNING.format(widget=self.name, name=name))

    def _embedded(self, props: dict[str, Any]) -> None:
        self._file_prop(props, "file", "filename", screen_file)
        group = prop_text(props.get("group_name")).strip()
        if group and "filename" in self.qt_props:
            file = prop_text(props.get("file")).strip()
            self.warn(f"{self.name}: shows all of {file}; Phoebus shows only the widgets in its group {group}")
        # Phoebus expands the embedded display with the widget's effective macros: the
        # group scope, then the widget's own (EmbeddedDisplayRepresentationUtil).
        macros = handed_macros(self.widget, self.widget.macros)
        if macros and "filename" not in self.qt_props and prop_text(props.get("file")).strip():
            # The file its macros formed was refused; the values that formed it go too.
            return
        if macros:
            raw = prop_text(props.get("file")).strip()
            values, formed = display_macros(macros, raw, self.name, self.warn)
            if not formed:
                # Refused as a refused file is; the values that would have formed it go too.
                if self.qt_props.pop("filename", None) is not None:
                    self.warn(FILE_REFERENCE_WARNING.format(widget=self.name, what="file", reference=raw))
            elif values:
                self.qt_props["macros"] = values
        raw = prop_text(props.get("resize")).strip()
        resize = EMBED_RESIZE.get(raw.upper() or "0")
        if resize is None:
            self.warn(f"{self.name}: resize {raw!r} not understood; no resize, with scroll bars")
        self.qt_props["resize"] = resize or EMBED_RESIZE["0"]

    def _xyplot(self, props: dict[str, Any]) -> None:
        traces = props.get("traces")
        trace_list = traces.findall("trace") if isinstance(traces, ET.Element) else []
        curves: list[dict[str, Any]] = []
        for index, trace in enumerate(trace_list):
            curve = self._curve(trace, index, trace_list)
            if curve is not None:
                curves.append(curve)
        self.qt_props["curves"] = curves
        x_axis = props.get("x_axis")
        self.qt_props["xAxis"] = self._axis(x_axis if isinstance(x_axis, ET.Element) else None, "x", "X")
        axes = props.get("y_axes")
        y_axis_list = axes.findall("y_axis") if isinstance(axes, ET.Element) else []
        self.qt_props["yAxes"] = [self._axis(axis, f"y{i}", "Y") for i, axis in enumerate(y_axis_list)] or [
            self._axis(None, "y0", "Y")
        ]
        legend = props.get("show_legend")
        # Phoebus shows the legend by default and its writer omits the default value.
        self.qt_props["showLegend"] = is_true(legend, self.rule_ctx, self.name) if legend is not None else True

    def _stripchart(self, props: dict[str, Any]) -> None:
        """A strip chart's time span, traces and value axes (stripchart.py)."""
        raw = prop_text(props.get("start", props.get("time_range"))).strip() or "1 minute"
        span = time_span(raw)
        if span is None:
            self.warn(f"{self.name}: strip chart time span {raw!r} not understood; 60 seconds shown")
        self.qt_props["timeRange"] = span or DEFAULT_SPAN_S
        end = prop_text(props.get("end")).strip()
        if end and end.lower() != "now":
            self.warn(f"{self.name}: strip chart end {end!r} not applied; the chart ends now")
        traces = props.get("traces")
        trace_list = traces.findall("trace") if isinstance(traces, ET.Element) else []
        out: list[dict[str, Any]] = []
        for trace in trace_list:
            text = (trace.findtext("y_pv") or "").strip()
            if not text:
                continue
            name = self._trace_name(trace, trace_list)
            channel = self.channel(text)
            if channel is None:
                self.declined.append(text)
                self.warn(TRACE_FORMULA_WARNING.format(widget=self.name, trace=name or text, pv=text))
                continue
            item: dict[str, Any] = {
                "pv": channel,
                "name": name,
                "axis": _int(trace.findtext("axis"), 0),
                "traceType": trace_type(_int(trace.findtext("trace_type"), 2)),
                "lineWidth": _number(trace.findtext("line_width"), 2, self.warn_number, "line_width"),
            }
            color = trace.find("color")
            if color is not None and color.find("color") is not None:
                item["color"] = self._nested_color(color.find("color"), "trace color")
            visible = trace.find("visible")
            if visible is not None and not is_true(visible, self.rule_ctx, self.name):
                item["visible"] = False
            out.append(item)
        self.qt_props["traces"] = out
        axes = props.get("y_axes")
        axis_list = axes.findall("y_axis") if isinstance(axes, ET.Element) else []
        self.qt_props["yAxes"] = [self._strip_axis(axis) for axis in axis_list] or [self._strip_axis(None)]
        self.warn(STRIPCHART_HISTORY_WARNING.format(widget=self.name))

    def _strip_axis(self, axis: ET.Element | None) -> dict[str, Any]:
        """One strip-chart value axis; absent fields take Phoebus's defaults."""

        def flag(tag: str, default: bool) -> bool:
            element = axis.find(tag) if axis is not None else None
            return is_true(element, self.rule_ctx, self.name) if element is not None else default

        out: dict[str, Any] = {
            "title": normalize_macro_syntax((axis.findtext("title") or "").strip()) if axis is not None else "",
            "autoscale": flag("autoscale", False),
            "logScale": flag("log_scale", False),
            "minimum": _number(axis.findtext("minimum") if axis is not None else None, 0, self.warn_number, "minimum"),
            "maximum": _number(
                axis.findtext("maximum") if axis is not None else None, 100, self.warn_number, "maximum"
            ),
            "grid": flag("show_grid", False),
            "visible": flag("visible", True),
        }
        color = axis.find("color") if axis is not None else None
        if color is not None and color.find("color") is not None:
            out["color"] = self._nested_color(color.find("color"), "axis color")
        return out

    def _axis(self, axis: ET.Element | None, name: str, default_label: str) -> dict[str, Any]:
        """One Phoebus axis -> an xy-plot axis; absent fields take Phoebus's defaults."""

        def flag(tag: str, default: bool) -> bool:
            element = axis.find(tag) if axis is not None else None
            return is_true(element, self.rule_ctx, self.name) if element is not None else default

        title = axis.find("title") if axis is not None else None
        label = default_label if title is None else normalize_macro_syntax((title.text or "").strip())
        return {
            "name": name,
            "label": label,
            "minRange": _number(axis.findtext("minimum") if axis is not None else None, 0, self.warn_number, "minimum"),
            "maxRange": _number(
                axis.findtext("maximum") if axis is not None else None, 100, self.warn_number, "maximum"
            ),
            "autoRange": flag("autoscale", False),
            "logMode": flag("log_scale", False),
            "grid": flag("show_grid", False),
            "visible": flag("visible", True),
        }

    def _curve(self, trace: ET.Element, index: int, traces: list[ET.Element] | None = None) -> dict[str, Any] | None:
        name = self._trace_name(trace, traces or [trace])
        curve: dict[str, Any] = {"name": name}
        for tag, key in (("x_pv", "x_channel"), ("y_pv", "y_channel")):
            text = (trace.findtext(tag) or "").strip()
            if not text:
                continue
            channel = self.channel(text)
            if channel is None:
                self.declined.append(text)
                self.warn(TRACE_FORMULA_WARNING.format(widget=self.name, trace=name or f"trace {index}", pv=text))
                return None
            curve[key] = channel
        color = trace.find("color")
        if color is not None and color.find("color") is not None:
            color = color.find("color")  # <color><color red=.../></color>
        if color is not None:
            hexed = self.coerce("color", color)
            if hexed is not None:
                curve["color"] = hexed
        curve["lineWidth"] = _number(trace.findtext("line_width"), 1, self.warn_number, "line_width")
        curve["lineStyle"] = _XY_PEN_STYLE.get(_int(trace.findtext("line_style"), 0), 1)
        curve["symbol"] = _XY_SYMBOL.get(_int(trace.findtext("point_type"), 0), "none")
        curve["symbolSize"] = _number(trace.findtext("point_size"), 10, self.warn_number, "point_size")
        curve["traceType"] = "none" if _int(trace.findtext("trace_type"), 1) == 0 else "line"
        curve["yAxisName"] = f"y{_int(trace.findtext('axis'), 0)}"
        return curve

    @staticmethod
    def _trace_name(trace: ET.Element, traces: list[ET.Element]) -> str:
        """The legend name: ``<name>``, else ``y_pv``; ``$(traces[N].field)`` resolves to trace N's field."""

        def text(element: ET.Element, tag: str) -> str:
            return normalize_macro_syntax((element.findtext(tag) or "").strip())

        element = trace.find("name")
        if element is None:
            return text(trace, "y_pv")
        name = normalize_macro_syntax((element.text or "").strip())
        match = _XY_TRACE_REF.fullmatch(name)
        if match is None or int(match.group(1)) >= len(traces):
            return name
        target, field_name = traces[int(match.group(1))], match.group(2)
        if field_name == "name" and target.find("name") is None:
            return text(target, "y_pv")
        return text(target, field_name)

    # -- rules ----------------------------------------------------------------
    def _rule_pvs(self, rule: BobRule) -> list[tuple[str, bool]] | None:
        """The rule's PVs with formulas interned; ``None`` (warned) if one is declined."""
        pvs: list[tuple[str, bool]] = []
        for pv, trigger in rule.pvs:
            text = pv.strip()
            if text.startswith("="):
                ref = lower_formula_pv(text, self.formula_ctx, widget=self.name)
                if ref is None:
                    self.declined.append(text)
                    self.warn(RULE_FORMULA_WARNING.format(widget=self.name, rule=rule.name, pv=text))
                    return None
                pvs.append((ref, trigger))
            elif text.startswith("loc://"):
                # Readers stay short-form; initializers live in the declarers.
                pvs.append((local_pv_key(text), trigger))
            else:
                pvs.append((pv, trigger))
        return pvs

    def _lower_rule(self, rule: BobRule, registry_id: str | None) -> RuleSpec | None:
        """Lower ``rule`` with its colour arms slotted on the rule's property (``Grid`` as fill vs line)."""
        color = self.rule_ctx.color
        if color is None:
            return lower_rule(rule, self.widget, self.rule_ctx, registry_id=registry_id)
        self.rule_ctx.color = color.with_slot(rule.prop_id)
        try:
            return lower_rule(rule, self.widget, self.rule_ctx, registry_id=registry_id)
        finally:
            self.rule_ctx.color = color

    def _rules(self, registry_id: str | None) -> None:
        for rule in self.widget.rules:
            spec = self._rule(rule, registry_id)
            if spec is not None:
                self.rules.append(spec)
            elif rule.prop_id == "enabled":
                self.enabled_rule_dropped = True

    def _rule(self, rule: BobRule, registry_id: str | None) -> RuleSpec | None:
        """``rule`` lowered, or ``None`` (warned) when it is not carried."""
        pvs = self._rule_pvs(rule)
        if pvs is None:
            return None
        spec = self._lower_rule(dataclasses.replace(rule, pvs=pvs), registry_id)
        if spec is None:
            return None
        if spec.default is None:
            # The IR requires a rule default; a colour with no static value and no
            # table default is Phoebus's named widget colour for that prop.
            fallback = _RULE_COLOR_FALLBACK.get(rule.prop_id)
            if fallback is None:
                self.warn(NO_DEFAULT_WARNING.format(widget=self.name, rule=rule.name))
                return None
            table = self.state.named or BUILTIN_NAMED_COLORS
            spec.default = named_color(fallback, table[fallback], rule.prop_id, self.state.color)
        if rule.prop_id == "enabled":
            # The runtime disables a node only on ``false``: a macro or other text there
            # would leave the widget enabled.
            values = [value for _expression, value in spec.conditions] + [spec.default]
            odd = next((value for value in values if not isinstance(value, bool)), None)
            if odd is not None:
                self.warn(ENABLED_RULE_VALUE_WARNING.format(widget=self.name, rule=rule.name, value=odd))
                return None
        return spec

    # -- scripts --------------------------------------------------------------
    def _scripts(self, registry_id: str | None) -> list:
        unlowered = []
        script_ctx = self.state.script_ctx
        for script in self.widget.scripts:
            before = len(self.warnings)
            spec = match_alarm_boilerplate(script, self.widget, self.rule_ctx, registry_id=registry_id)
            if spec is not None:
                self.rules.append(spec)
                continue
            if len(self.warnings) > before:
                unlowered.append(script)  # boilerplate, but skipped with a warning
                continue
            mark = len(script_ctx.warnings)
            candidate = match_loc_formula(script, self.widget, script_ctx)
            self.warnings.extend(script_ctx.warnings[mark:])
            del script_ctx.warnings[mark:]
            if candidate is None:
                unlowered.append(script)
                continue
            self._script_actions.extend(candidate.actions)
            if candidate.expression is not None and candidate.target_key is not None:
                name = self.state.builder.formulas.intern(candidate.expression, candidate.bindings)
                self.targets.append((candidate.target_key, name, candidate.target_pv or candidate.target_key))
        return unlowered


# --------------------------------------------------------------------------
# Tree walk
# --------------------------------------------------------------------------
def _lower_tree(
    widgets: list[BobWidget], state: _File, parent: BobWidget | None, origin: tuple[Any, Any]
) -> list[SourceNode]:
    """Lower ``widgets`` in document order; one widget's failure costs that widget, not the screen.

    A widget whose lowering raises (malformed input the lowering code did not expect)
    becomes an ``unknown-widget`` placeholder carrying its raw props and the failure as a
    warning, like the EDM adapter's; its children are still lowered under it.
    """
    nodes: list[SourceNode] = []
    for widget in widgets:
        pending: list[str] = []
        try:
            geometry = _geometry(widget, parent, origin, pending.append)
            lowering = _WidgetLowering(widget, state, geometry)
            lowering.warnings.extend(f"{widget.name}: {message}" for message in pending)
            node = lowering.lower()
        except Exception as exc:  # noqa: BLE001 - one bad widget must not abort the screen
            logger.warning(
                "Phoebus %s %r failed to convert; emitting a placeholder", widget.type, widget.name, exc_info=True
            )
            geometry = (origin[0], origin[1], *default_size(widget.type))
            node = SourceNode(
                qt_class=None,
                geometry=geometry,
                raw_class=widget.type,
                raw_props=_raw_props(widget),
                placeholder_reason=conversion_failure(f"{widget.type} {widget.name!r}", exc),
            )
        else:
            if lowering.named_props:
                state.named_props[id(node)] = lowering.named_props
            for key, name, pv in lowering.targets:
                state.targets.setdefault(key, _Target(name=name, pv=pv, widget=widget.name, node=node))
        if widget.type == "navtabs" and node.placeholder_reason is None:
            node.children = navtab_pages(widget, geometry, node.warnings.append)
        elif widget.type == "template" and node.placeholder_reason is None:
            node.children = template_nodes(widget, geometry, node.warnings.append)
        elif widget.type == "tabs" and node.placeholder_reason is None:
            node.children = tab_nodes(
                widget, geometry, lambda children, corner: _lower_tree(children, state, widget, corner)
            )
        else:
            node.children = _lower_tree(widget.children, state, widget, (geometry[0], geometry[1]))
        nodes.append(node)
    return nodes


def _retarget_value(value: Any, targets: dict[str, _Target]) -> Any:
    if isinstance(value, str) and value.strip().startswith("loc://"):
        target = targets.get(local_pv_key(value))
        if target is not None:
            target.readers += 1
            return f"formula://{target.name}"
    return value


def _retarget(nodes: list[SourceNode], targets: dict[str, _Target]) -> None:
    """Point every reader of a loc-formula target at its ``formula://`` formula."""
    for node in nodes:
        props = node.qt_props
        for key in ("channel", "readbackChannel"):
            if key in props:
                props[key] = _retarget_value(props[key], targets)
        for curve in props.get("curves", []) if isinstance(props.get("curves"), list) else []:
            for key in ("x_channel", "y_channel"):
                if key in curve:
                    curve[key] = _retarget_value(curve[key], targets)
        for rule in node.rules:
            rule.pvs = [(_retarget_value(pv, targets), trigger) for pv, trigger in rule.pvs]
        _retarget(node.children, targets)


def _screen_size(display: BobDisplay, warn: Callable[[str], None]) -> tuple[Any, Any]:
    default_w, default_h = DISPLAY_DEFAULT_SIZE
    props = display.props
    return _number(props.get("width"), default_w, warn, "width"), _number(
        props.get("height"), default_h, warn, "height"
    )


def _display_to_ir(
    display: BobDisplay,
    *,
    screen_id: str,
    registry: RegistryClient | None,
    color_def_path: str | Path | None,
    scheme: SchemeLike | None = None,
    confine_file_refs: bool = False,
) -> ScreenIR:
    registry = registry or VendoredRegistry()
    builder = IRBuilder(registry)
    file_warnings: list[str] = []
    named = load_color_def(color_def_path, file_warnings) if color_def_path else None
    color = None if scheme is None else ColorContext.from_scheme(scheme, named or dict(BUILTIN_NAMED_COLORS))

    declarer_warnings: list[str] = []
    declarers = plan_declarers(display.widgets, registry, warn=declarer_warnings.append)
    state = _File(
        builder=builder,
        registry=registry,
        named=named,
        script_ctx=ScriptFileContext(writers=build_writer_census(display.widgets)),
        base_dir=display.path.parent if display.path is not None else None,
        confine_file_refs=confine_file_refs,
        color=color,
    )
    for message in declarer_warnings:
        widget = message.split(": ", 1)[0]
        state.declarer_warnings.setdefault(widget, []).append(message)

    nodes = _lower_tree(display.widgets, state, None, (0, 0))
    size = _screen_size(display, lambda message: file_warnings.append(f"display: {message}"))
    _retarget(nodes, state.targets)
    for target in state.targets.values():
        if target.readers == 0:
            target.node.warnings.append(NO_READER_WARNING.format(widget=target.widget, name=target.name, pv=target.pv))
    background = None
    bg = display.props.get("background_color")
    if isinstance(bg, ET.Element):
        background = coerce_value(
            "color", bg, RuleContext(named_colors=named, warnings=file_warnings, color=color), "display"
        )
        if isinstance(background, str) and background.startswith("#") and len(background) == 9:
            # JFXRepresentation.updateBackground paints the display from the colour's red,
            # green and blue alone: its alpha is not used.
            background = background[:7]
    if background is None:
        # Phoebus paints an undeclared display background with the named colour
        # Background: the colour file's, else the built-in. With a scheme it is the
        # scheme's Display_Background when that equals it; otherwise the literal, with a
        # parity note.
        rgb = (named or BUILTIN_NAMED_COLORS)[DISPLAY_BACKGROUND_DEFAULT]
        background = named_color("Display_Background", rgb, "background_color", color)
    # Text and the ground under it become roles together or stay literal together.
    background = pair_text_colors(
        nodes,
        background,
        color,
        lambda node, prop: state.named_props.get(id(node), {}).get(prop),
    )
    # Phoebus draws the alarm border of a PV widget, and a disconnected widget's, in the
    # named colours of its colour file (RegionBaseRepresentation); the screen states them.
    # They stay literal under a scheme: a palette no widget may use adds no parity notes.
    table = named or BUILTIN_NAMED_COLORS
    phoebus_alarms = {
        name: named_color(name, table[name], "border_alarm_sensitive", None) for name in _ALARM_COLOR_NAMES
    }
    # Scheme parity notes are aggregated over the whole document and lead the file warnings.
    if color is not None:
        file_warnings[:0] = color.parity_notes()
    # File-level problems (color.def parse errors, the display background) have no
    # widget of their own; they land on the first widget node so none is lost.
    if file_warnings and nodes:
        nodes[0].warnings[:0] = file_warnings
    _finalise_warnings(nodes)
    return builder.build_screen(
        screen_id=screen_id,
        title=screen_id,
        source_type=SOURCE_TYPE,
        size=size,
        top_level=declarers + nodes,
        background=background,
        # Phoebus shows a reference no macro sets as written: none is declared with an
        # invented default, so the runtime leaves it as written too (and no channel or
        # writer is formed from it). Declared: the display macros a macro list would
        # shadow (``handed_macros``), which the runtime expands over the handed ones.
        macros=[
            MacroDeclaration(name=name, default=normalize_macro_syntax(value))
            for name, value in display.display_macros.declared.items()
        ],
        phoebus_alarms=phoebus_alarms,
    )


def _finalise_warnings(nodes: list[SourceNode]) -> None:
    for node in nodes:
        node.warnings = _dedupe(node.warnings)
        _finalise_warnings(node.children)


def bob_file_to_ir(
    path: str | Path,
    *,
    registry: RegistryClient | None = None,
    color_def_path: str | Path | None = None,
    scheme: SchemeLike | None = None,
    confine_file_refs: bool = False,
) -> ScreenIR:
    """Parse a Phoebus ``.bob`` file and build its Screen IR.

    ``color_def_path`` names a Phoebus ``color.def`` whose entries overlay the built-in
    named colours (``<color name="...">``). With a flattened colour ``scheme`` (any
    :class:`~pydmconverter.colors.SchemeLike`: ``.flat``, ``.imports``, ``.sources`` and
    ``.meta``; Canopy passes its own flattening result), named colours the scheme
    imports become roles under the parity rule
    (:func:`~pydmconverter.colors.named_color`); ``None`` keeps today's literal hex. ``registry`` defaults to the vendored
    widget registry. The screen id and title are the file stem. Raises
    :class:`~pydmconverter.bob.parser.BobParseError` on malformed XML; every other
    problem becomes a warning on the node it concerns. ``confine_file_refs`` is for
    untrusted input: a script or execute-action file is read only when it resolves inside
    the file's directory, and every one refused is a warning on its node.
    """
    source = Path(path)
    display = parse_bob(source, confine_file_refs=confine_file_refs)
    return _display_to_ir(
        display,
        screen_id=source.stem,
        registry=registry,
        color_def_path=color_def_path,
        scheme=scheme,
        confine_file_refs=confine_file_refs,
    )
