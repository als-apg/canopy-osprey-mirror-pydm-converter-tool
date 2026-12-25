"""Lowerers for caQtDM write buttons: caMessageButton and caToggleButton.

Both become a ``pv-button`` (camessagebutton.h:42-63, catogglebutton.h:43-64).
caQtDM asks for no confirmation anywhere, so none is added.

caMessageButton is a momentary button (``buttonType`` push). Its label is the ``label`` property, or the
inherited Designer ``text`` when ``label`` is absent (camessagebutton.cpp:63-67). It writes ``pressMessage`` on a
left-mouse press and ``releaseMessage`` on the release (camessagebutton.cpp:175-185); an empty message writes nothing on
that edge (lib:7982-8017). Each message is stated as written, after the caFrame macro expansion, as a string
``pressValue`` / ``releaseValue``: the viewer reads it at the write by the channel's kind, so
a string channel gets the text verbatim as caQtDM's caSTRING branch does. A text holding a macro only the
runtime expands is stated as written. The mode is decided from the expanded texts, a blank-only one counting
as empty: an empty press message states ``writesOnPress`` false, with the release message as
``releaseValue`` when it is not empty. A button with both messages empty and no channel writes nothing
anywhere, and warns so.
A non-zero ``disableChannel`` disables the button, so it becomes an ``enabled`` rule: enabled while the
channel is 0.

caToggleButton is a tristate QCheckBox: a check indicator and its text (catogglebutton.h:36,
catogglebutton.cpp:37, 44). Every one becomes a ``pv-checkbox`` stating ``onValue`` / ``offValue``,
its 1 / 0 ones included; a value missing from the ``.ui`` takes caQtDM's default
(``1`` / ``0``, catogglebutton.cpp:58-59, the values Designer omits). The values are trimmed and read by the
terms :func:`integer_text` and :func:`number_text`: integer text is stated as that number and other
text as the string, a state label that starts with a digit (``10 Hz``) included; a value that is blank or
a number that is not integer text (``2.5``, ``1e0``, ``0x1``) keeps the toggle read-only, as caQtDM
writes 0 for it on an integer channel. The
check box is drawn on caQtDM's palette Base: on first show caToggleButton reads palette Base and
Text (catogglebutton.cpp:210-225), and its style sheet's ``background-color`` is what Qt fills the box with.
In ``Default`` mode that sheet is the palette Base and Text (catogglebutton.cpp:97-100): the colours step states
them as ``backgroundColor`` and ``foregroundColor`` (white and black unless the ``.ui`` palette sets them). In a
non-``Default`` mode the ``foregroundColor`` is the authored ``foreground`` (black when the ``.ui`` has none); the
sheet carries the authored ``background``, or the class's transparent (200,200,200,0) one (catogglebutton.cpp:49),
once caQtDM applies it: always in an Alarm mode, and in Static only when the ``.ui`` sets a colour (``setColors``
returns early on the class colours, catogglebutton.cpp:93). Otherwise the box keeps the palette Base. A disconnected
caToggleButton turns white on white in a non-``Default`` mode and does not change in ``Default``
(catogglebutton.cpp:97-100, 153): ``disconnectedStyle`` ``toggle`` / ``plain``.

A writer whose own Qt ``enabled`` is false is read-only: the node keeps its type, gets
``enabled`` false, has no ``enabled`` rule and warns. caQtDM never disables a caToggleButton itself. Ancestors and
soft channels are the write guards' job. Every node is recorded in ``ctx.writers`` (its address, or ``None`` with no
channel).

Colours: only the static colours are set here (the alarm-colours step owns alarm colouring). A
``Default`` colour mode takes the stylesheet colours, so the authored colours are carried in every other
mode; caMessageButton's mode defaults to Static, caToggleButton's to Default. A colour the
``.ui`` leaves out is caQtDM's own default for the class (:data:`BUTTON_DEFAULT_COLOURS`), not
the viewer's: :func:`button_colours` gives both, and the navigation lowerers use it for caRelatedDisplay,
caShellCommand and caScriptButton.

caMessageButton in a non-``Default`` mode draws a 3 px outset border in its background ``darker(150)``
(camessagebutton.cpp:82-87, 111): :func:`~pydmconverter.caqtdm.colors.button_frames` states it as the
node's outline, where every other push button gets the 1 px resting outline (so adjacent buttons stay
apart, the wmsignal slab).

Fonts: :func:`fitted_font_px` with the ``fontScaleMode`` (missing means WidthAndHeight) over the label
text; mode None keeps the Designer font. A caToggleButton fits its text to the room beside the check box.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm import reasons
from pydmconverter.caqtdm.fonts import FUSION_BUTTON_INSET, set_font_size
from pydmconverter.caqtdm.guards import READ_ONLY_WARNING
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.caqtdm.widgets.text import _mode
from pydmconverter.ir.source import RuleSpec, SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

NO_WRITE_WARNING = "{widget}: pressMessage and releaseMessage are both empty; the button writes nothing"
# caQtDM writes 0 on an integer channel for a toggle value that is not integer text.
TOGGLE_NUMBER_LIKE_REASON = (
    "trueValue/falseValue {true}/{false}: {value} is blank or reads as a number without being integer text, "
    "which caQtDM writes as 0 on an integer channel"
)
TOGGLE_NUMBER_LIKE_LABEL = "Read-only: caQtDM writes {true}/{false}, and {value} is not a whole number it can write"

# How a written value reads (integer, number), judged on trimmed text.
_INTEGER_RE = re.compile(r"[+-]?[0-9]+")
_DECIMAL_RE = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_HEX_RE = re.compile(r"0[xX][0-9a-fA-F]+")
_INT32 = (-(2**31), 2**31 - 1)
# caQtDM's own (foreground, background) of a button whose ``.ui`` sets no colour.
BUTTON_DEFAULT_COLOURS: dict[str, tuple[str, str]] = {
    # thisForeColor = Qt::black (camessagebutton.cpp:38); setBackground(QColor(0xe8, 0xe8, 0xe8)) (:48).
    "caMessageButton": ("#000000", "#e8e8e8"),
    # caRowColMenu: thisForeColor = Qt::black, thisBackColor = Qt::gray (carowcolmenu.cpp:49-51), put on
    # every cell's style sheet (carowcolmenu.cpp:315-400).
    "caRelatedDisplay": ("#000000", "#a0a0a4"),
    "caShellCommand": ("#000000", "#a0a0a4"),
    # caScriptButton stores Qt::black / Qt::gray (cascriptbutton.cpp:48-49) but applies them only in
    # setForeground / setBackground (:105-118); with neither in the .ui the push button keeps Qt's
    # palette: Button (239, 239, 239) and ButtonText black.
    "caScriptButton": ("#000000", "#efefef"),
}
# caToggleButton's class colours: QColor(200,200,200,0), transparent, on black (catogglebutton.cpp:49-50).
_TOGGLE_FOREGROUND = "#000000"
_TOGGLE_BACKGROUND = "#c8c8c800"
CHECKBOX_INDICATOR_PX = 30
#: A caMessageButton outside Default draws a 3 px sheet border with no padding (camessagebutton.cpp:82-87); its
#: label fits inside it. In Default it has no sheet (camessagebutton.cpp:69-76): the Fusion frame,
#: :data:`~pydmconverter.caqtdm.fonts.FUSION_BUTTON_INSET`.
MESSAGE_LABEL_INSET = 3
"""The width of the viewer's check box and the gap before its label, which a caToggleButton's text cannot use."""
# Properties a later step reads from the CaWidget (visibility, alarm colours): neither carried nor dropped.
_LATER_STEPS = frozenset(
    {"colorMode", "colMode", "alarmHandling", "visibility", "visibilityCalc", "channelB", "channelC", "channelD"}
)
# Properties every lowerer here reads, whether or not the read produces a qt prop.
_READ = frozenset({"channel", "foreground", "background", "fontScaleMode", "fontSize", "enabled"})


def integer_text(text: str) -> int | None:
    """Integer text: what Qt ``QString::toInt`` base 10 takes after trimming (a sign and decimal digits, in the
    signed 32-bit range), as that number; ``None`` for any other text."""
    stripped = text.strip()
    if not _INTEGER_RE.fullmatch(stripped):
        return None
    value = int(stripped)
    return value if _INT32[0] <= value <= _INT32[1] else None


def number_text(text: str) -> bool:
    """Number text: after trimming, a finite decimal number in ``strtod`` syntax, or ``0x`` / ``0X`` and hex digits.

    Python's own parsers take ``_`` separators, ``inf`` and ``nan``, which these terms do not, so the forms are
    matched explicitly.
    """
    stripped = text.strip()
    if _HEX_RE.fullmatch(stripped):
        return True
    return bool(_DECIMAL_RE.fullmatch(stripped)) and math.isfinite(float(stripped))


def button_colours(widget: CaWidget) -> dict[str, str]:
    """The ``foregroundColor`` / ``backgroundColor`` qt props a caQtDM button shows.

    Each is the ``.ui`` colour (``foreground`` / ``background``) when set, else caQtDM's default for the
    class (:data:`BUTTON_DEFAULT_COLOURS`). A class without an entry gets only the ``.ui`` colours. The
    caller merges the result into its node's ``qt_props``; colour modes are not looked at (a ``Default``
    mode is the colours step's job).
    """
    defaults = BUTTON_DEFAULT_COLOURS.get(widget.cls, (None, None))
    colours: dict[str, str] = {}
    for prop, key, default in (
        ("foreground", "foregroundColor", defaults[0]),
        ("background", "backgroundColor", defaults[1]),
    ):
        value = widget.props.get(prop)
        if isinstance(value, str) and value:
            colours[key] = value
        elif default is not None:
            colours[key] = default
    return colours


def _static_text(widget: CaWidget, ctx: Context, key: str, warnings: list[str]) -> str:
    text = widget.props.get(key)
    if text is None:
        return ""
    text = str(text)
    if text in ctx.frame_unresolved:
        return text
    text, found = normalize_text(text)
    warnings.extend(found)
    return text


class _Button:
    """Shared state of one button lowering: warnings, props, rules and the read-only switch."""

    def __init__(self, widget: CaWidget, ctx: Context, colour_default: str) -> None:
        self.widget = widget
        self.ctx = ctx
        self.warnings: list[str] = []
        self.qt_props: dict[str, Any] = {}
        self.node_props: dict[str, Any] = {}
        self.rules: list[RuleSpec] = []
        self.read = set(_READ)
        text = widget.props.get("channel")
        self.address = ctx.channel(text, self.warnings) if isinstance(text, str) and text.strip() else None
        ctx.writers[id(widget)] = self.address
        if self.address:
            self.qt_props["channel"] = self.address
        self.static_colours = _mode(widget, colour_default) != "Default"

    def label(self, key: str, inset: int = 0) -> None:
        """The caption ``key``, its font fitted to the box less ``inset`` px a side (:func:`contents_box`)."""
        self.read.add(key)
        text = _static_text(self.widget, self.ctx, key, self.warnings)
        self.qt_props["text"] = text
        geometry = self.widget.geometry
        box = geometry[2:] if geometry is not None else None
        set_font_size(self.qt_props, self.widget.props, box, text, inset=inset)

    def text(self, key: str, default: str = "") -> str:
        """The ``.ui`` text of ``key`` as written, after the caFrame macro expansion (macros in IR form)."""
        self.read.add(key)
        raw = self.widget.props.get(key, default)
        if raw is None:
            return default
        if isinstance(raw, bool):
            raw = int(raw)
        raw = str(raw)
        if raw not in self.ctx.frame_unresolved:
            raw, found = normalize_text(raw)
            self.warnings.extend(found)
        return raw

    def read_only(self, reason: str, label: str) -> None:
        """Make the node read-only: ``enabled`` false, no ``enabled`` rule to re-enable it, a warning, and
        ``label``, the operator's short reason, as its hover label."""
        self.node_props["enabled"] = False
        self.rules = [rule for rule in self.rules if rule.target_property != "enabled"]
        self.warnings.append(READ_ONLY_WARNING.format(widget=self.widget.name, reason=reason))
        reasons.add(self.node_props, label)

    def own_enabled(self) -> None:
        """A writer whose own Qt ``enabled`` is false is read-only."""
        if self.widget.props.get("enabled") is False:
            self.read_only("its Qt enabled property is false", reasons.UI_DISABLED)

    def node(self, qt_class: str = "PyDMPushButton", registry_id: str = "pv-button") -> SourceNode:
        return SourceNode(
            qt_class=qt_class,
            registry_id=registry_id,
            qt_props=self.qt_props,
            geometry=self.widget.geometry or (0, 0, 0, 0),
            rules=self.rules,
            raw_class=self.widget.cls,
            warnings=self.warnings,
            dropped_props=[k for k in self.widget.props if k not in self.read and k not in _LATER_STEPS],
            node_props=self.node_props,
        )


def _lower_message(widget: CaWidget, ctx: Context) -> SourceNode:
    low = _Button(widget, ctx, "Static")
    if low.static_colours:
        low.qt_props.update(button_colours(widget))
    # setLabel overrides the inherited QPushButton text only when ``label`` is set
    # (camessagebutton.cpp:63-67); without one the Designer ``text`` is what caQtDM shows.
    inset = MESSAGE_LABEL_INSET if low.static_colours else FUSION_BUTTON_INSET
    if "label" in widget.props:
        low.read.add("text")
        low.label("label", inset)
    else:
        low.read.add("label")
        low.label("text", inset)
    low.qt_props["buttonType"] = "push"
    # Each message as written, read at the write; a blank one writes nothing.
    press = low.text("pressMessage")
    release = low.text("releaseMessage")
    if press.strip():
        low.qt_props["pressValue"] = press
    else:
        low.qt_props["caWritesOnPress"] = False  # A press writes nothing
    if release.strip():
        low.qt_props["releaseValue"] = release
    if not press.strip() and not release.strip() and not low.address:
        low.warnings.append(NO_WRITE_WARNING.format(widget=widget.name))
    low.read.add("disableChannel")
    disable = widget.props.get("disableChannel")
    if isinstance(disable, str) and disable.strip():
        address = ctx.channel(disable, low.warnings)
        low.rules.append(RuleSpec("enabled", "disableChannel", [(address, True)], [("{0} == 0", True)], False))
    low.own_enabled()
    return low.node()


def _lower_toggle(widget: CaWidget, ctx: Context) -> SourceNode:
    """caToggleButton -> ``pv-checkbox`` with ``onValue`` / ``offValue``."""
    low = _Button(widget, ctx, "Default")
    shown = [low.text(key, default).strip() for key, default in (("trueValue", "1"), ("falseValue", "0"))]
    for prop, text in zip(("caOnValue", "caOffValue"), shown):
        number = integer_text(text)
        low.qt_props[prop] = number if number is not None else text
    for text in shown:
        if not text or (number_text(text) and integer_text(text) is None):
            values = {"true": shown[0] or "''", "false": shown[1] or "''", "value": text or "''"}
            low.read_only(TOGGLE_NUMBER_LIKE_REASON.format(**values), TOGGLE_NUMBER_LIKE_LABEL.format(**values))
            break
    return _toggle_checkbox(low)


def _toggle_checkbox(low: _Button) -> SourceNode:
    """caToggleButton: a ``pv-checkbox`` (catogglebutton.h:36)."""
    widget = low.widget
    low.read.add("text")
    low.qt_props["text"] = _static_text(widget, low.ctx, "text", low.warnings)
    if low.static_colours:
        low.qt_props["foregroundColor"] = widget.props.get("foreground") or _TOGGLE_FOREGROUND
        # The box is filled with the sheet's background once caQtDM applies the sheet: always in an Alarm mode,
        # in Static only when a .ui colour differs from the class's (setColors returns early, catogglebutton.cpp:93).
        # Otherwise the colours step states the palette Base.
        stated = any(isinstance(widget.props.get(key), str) for key in ("foreground", "background"))
        if stated or _mode(widget, "Default").startswith("Alarm"):
            background = widget.props.get("background")
            low.qt_props["caBackgroundColor"] = background if isinstance(background, str) else _TOGGLE_BACKGROUND
    # Disconnected: setColors(white, white) restyles only a non-Default mode (catogglebutton.cpp:97-100, 153).
    low.qt_props["caDisconnectedStyle"] = "toggle" if low.static_colours else "plain"
    # caToggleButton fits its font to the text space beside the check indicator (WidthAndHeight by default,
    # catogglebutton.cpp:63, 177-185); mode None keeps the .ui font. The space is the viewer's: the box less
    # its check box and gap.
    geometry = widget.geometry
    box = geometry[2:] if geometry is not None else None
    set_font_size(low.qt_props, widget.props, box, low.qt_props["text"], reserve=CHECKBOX_INDICATOR_PX)
    low.own_enabled()
    return low.node("PyDMCheckbox", "pv-checkbox")


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caMessageButton": _lower_message,
    "caToggleButton": _lower_toggle,
}
