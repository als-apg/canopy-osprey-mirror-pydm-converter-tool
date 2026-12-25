"""Post-lowering step: caQtDM alarm and dynamic colour modes as node rules.

:func:`run` makes one sweep over ``ctx.nodes`` after every widget is lowered.

Modes. Each class reads ``colorMode`` (``colMode`` on older files). A widget without one has its
class's own default, :data:`DEFAULT_MODES` (taken from the caQtDM constructors): ``Default`` for the
readouts, ``caTextEntry``, ``caToggleButton``, ``caMenu`` and ``caChoice``; ``Static`` otherwise.

- ``Static``: the saved colours, which the lowerers already carried; only a ``caMeter``, whose
  lowerer does not, has its colours here (:func:`_meter`: caQtDM's ``colorTheme`` of
  ``baseColor.darker(150)``, as :func:`qt_shade` computes Qt's shades).
- ``Default``: caQtDM takes the colours of the widget's palette, which an inherited stylesheet
  may set (calineedit.cpp:180-190, calinedraw.cpp:769-775, camultilinestring.cpp:253-260,
  camenu.cpp:118-121, catogglebutton.cpp:97-100: palette Base and Text; cachoice.cpp:231 draws
  plain QPushButtons: Button and ButtonText). The node gets those roles from the ``.ui`` palette
  of the widget or its ancestors, else Qt's default palette (:data:`FALLBACK_FOREGROUND`,
  :data:`FALLBACK_BACKGROUND`); :func:`run_stylesheets` then lays any matching stylesheet colour
  over them.
- ``Alarm`` / ``Alarm_Static`` / ``Alarm_Default``: a severity rule on each recoloured property, on
  the model of the alarm rules in ``bob/scripts.py``: severity 0, 1 and 2 give caQtDM's fixed
  colours :data:`ALARM_COLOURS` (alarmdefs.h), and severity 3 (INVALID) :data:`INVALID_COLOUR`,
  except on a readout in ``Alarm_Default``. Disconnected follows the runtime: no
  condition matches, so the rule's default is the colour the property has without the rule (the
  saved colour in ``Alarm``/``Alarm_Static``, the fallback in ``Alarm_Default``, which also puts the
  fallback colours on the side that is not recoloured; :data:`ALARM_DEFAULT` for a colour with no
  saved value).

What is recoloured, by family: readouts and ``caTextEntry`` the
foreground, or the background when ``alarmHandling`` is ``onBackground``; ``caLabel`` and
``caLabelVertical`` the foreground; ``caGraphics`` and ``caPolyLine`` the fill and the line; the
numeric inputs, ``caSlider``, ``caMenu``, ``caChoice`` and ``caMessageButton`` the background;
``caLed`` the LED colour itself (its value states are cleared, the colour is the fallback colour);
``caByte`` the true-bit colour; ``caThermo`` the bar fill; ``caToggleButton`` the text, on both the
``pv-checkbox`` and the flat ``pv-button`` (connected, caQtDM calls ``setColors(thisBackColor, c)``, so the
background keeps its colour, catogglebutton.cpp:130-157; ``setColors(c, c)``, white on white, is only the
NOTCONNECTED state, which the ``pv-checkbox`` states as its ``disconnectedStyle``);
a ``caToggleButton``'s check box sits on the palette Base: ``Default`` mode states it as the box's
``backgroundColor`` with the Text foreground, and so does ``Static`` when the lowerer left the class colours
in place, as caQtDM then sets no sheet of its own (:func:`_toggle_box`, catogglebutton.cpp:93, 210-225).
A target with none of these properties gets a warning naming the mode. Two classes take no severity
rule: a ``caMeter`` alarm mode is the ``pv-meter``'s ``alarmSensitive`` (:func:`_meter`: the face in the
severity colour, the surround a darker shade of it, cameter.cpp:313-327, 363-399), and a ``caThermo``
alarm mode its lowerer already made the ``pv-tank``'s ``alarmSensitive``.

The severity source: the channel's severity, except that ``limitsMode=User`` on a readout,
``caTextEntry``, ``caThermo`` (or ``caSlider`` with both limits from the user) means "major outside
minValue..maxValue, otherwise no alarm" (calineedit.cpp, cathermo.cpp:340-352), a rule on the value.
A local channel (``loc://``: a soft or internal channel) never has a severity, so caQtDM shows it
NO_ALARM and the colour is carried statically as :data:`ALARM_COLOURS` [0]; any other channel with
no alarm severity (another plugin) cannot drive a severity rule, so the mode warns instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.local_pv import is_gateway_channel
from pydmconverter.caqtdm.classes import CAQTDM_CLASSES
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.passes import warn as _warn
from pydmconverter.caqtdm.widgets.graphics import FRAME_BACKGROUND, FRAME_FOREGROUND
from pydmconverter.caqtdm.widgets.navigation import sheet_border
from pydmconverter.ir.registry import VendoredRegistry
from pydmconverter.ir.source import RuleSpec, SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

# caQtDM's alarm colours (alarmdefs.h): NO_ALARM, MINOR_ALARM, MAJOR_ALARM.
ALARM_COLOURS = {0: "#00cd00", 1: "#ffff00", 2: "#ff0000"}
# INVALID_ALARM (severity 3) is AL_WHITE (alarmdefs.h) on every class that takes an alarm colour
# (caled.cpp:106-109, cabyte.cpp:152-154, cameter.cpp:381); a readout turns white only in
# Alarm_Static and keeps its initial colours in Alarm_Default (calineedit.cpp:663-672,
# camultilinestring.cpp:324-333), which the rule's default already gives.
INVALID_COLOUR = "#ffffff"
# The colours a ``Default`` mode shows when no palette or stylesheet sets them: Qt's default
# palette Text and Base (see QT_DEFAULT_PALETTE), which caQtDM runs with (caQtDM.cpp:557-575).
FALLBACK_FOREGROUND = "#000000"
FALLBACK_BACKGROUND = "#ffffff"
# caQtDM's AL_DEFAULT (alarmdefs.h): the default of a severity rule on a colour that has no saved value.
ALARM_DEFAULT = "#888888"

# The class's colour mode when the widget has no ``colorMode`` (caQtDM constructors).
DEFAULT_MODES: dict[str, str] = {
    "caLineEdit": "Default",
    "caTextEntry": "Default",
    "caLineDraw": "Default",
    "caMultiLineString": "Default",
    "caToggleButton": "Default",
    "caMenu": "Default",
    "caChoice": "Default",
    "caLabel": "Static",
    "caLabelVertical": "Static",
    "caGraphics": "Static",
    "caPolyLine": "Static",
    "caNumeric": "Static",
    "caApplyNumeric": "Static",
    "caSpinbox": "Static",
    "caLed": "Static",
    "caByte": "Static",
    "caByteController": "Static",
    "caMeter": "Static",
    "caSlider": "Static",
    "caThermo": "Static",
    "caMessageButton": "Static",
}

NO_TARGET_WARNING = "{widget}: colorMode {mode} is not carried; {target} has no colour to recolour"
NO_CHANNEL_WARNING = "{widget}: colorMode {mode} is not carried; the widget has no channel"
NO_SEVERITY_WARNING = "{widget}: colorMode {mode} is not carried; {channel} has no alarm severity"


def is_soft_channel(address: str) -> bool:
    """A caQtDM soft channel: a local or internal one (``loc://``) or a computed caCalc variable (the ``calc://``
    URL the converter gives it). caQtDM holds both in its soft-PV table, which carries no severity."""
    return address.startswith(("loc://", "calc://"))


USER_LIMITS_WARNING = (
    "{widget}: colorMode {mode} with user limits is not carried; minValue/maxValue are not both numbers"
)
#: The user limits a class checks where the ``.ui`` omits them: its constructor's (caslider.cpp:117-118,
#: calineedit.cpp:109-110, which caTextEntry inherits, calinedraw.cpp:82-83, qwt_thermo_marker_61.cpp:110-111).
#: A caMultiLineString has no limits.
_DEFAULT_LIMITS = {
    "caSlider": (-50.0, 50.0),
    "caThermo": (0.0, 100.0),
    "caLineEdit": (0.0, 0.0),
    "caLineDraw": (0.0, 0.0),
    "caTextEntry": (0.0, 0.0),
}

_READOUTS = frozenset({"caLineEdit", "caLineDraw", "caMultiLineString", "caTextEntry"})
# Recoloured qt props per class (readouts are chosen by ``alarmHandling``).
_RECOLOURED: dict[str, tuple[str, ...]] = {
    "caLabel": ("foregroundColor",),
    "caLabelVertical": ("foregroundColor",),
    "caGraphics": ("brushColor", "penColor"),
    "caPolyLine": ("brushColor", "penColor"),
    "caNumeric": ("backgroundColor",),
    "caApplyNumeric": ("backgroundColor",),
    "caSpinbox": ("backgroundColor",),
    "caLed": ("fallbackColor",),
    "caByte": ("onColor",),
    "caByteController": ("onColor",),
    "caSlider": ("backgroundColor",),
    "caThermo": ("fillColor",),
    "caMenu": ("backgroundColor",),
    "caChoice": ("backgroundColor",),
    "caMessageButton": ("backgroundColor",),
    "caToggleButton": ("foregroundColor",),
}
_FALLBACK = {"foregroundColor": FALLBACK_FOREGROUND, "backgroundColor": FALLBACK_BACKGROUND}
# The palette roles (foreground, background) a class's ``Default`` mode paints with.
_DEFAULT_ROLES: dict[str, tuple[str, str]] = {"caChoice": ("ButtonText", "Button")}
_BASE_ROLES = ("Text", "Base")
_USER_LIMITS = frozenset({"User", "User_Limits"})

_registry = VendoredRegistry()


def run(ctx: Context) -> None:
    """Apply the colour mode of every lowered widget of a class that has one in caQtDM."""
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or widget.cls not in DEFAULT_MODES:
            continue
        mode = _enum(widget.props.get("colorMode", widget.props.get("colMode")), DEFAULT_MODES[widget.cls])
        if widget.cls == "caMeter":
            _meter(widget, node, mode)
            continue
        if mode == "Static":
            if widget.cls == "caToggleButton":
                _toggle_box(widget, node, ctx)
            continue
        if mode in ("Default", "Alarm_Default"):
            _fallback(widget, node, ctx)
        if mode.startswith("Alarm") and node.qt_props.get("caAlarmSensitive") is not True:
            _alarm(widget, node, mode, ctx)


# A frame's colours (palette, stylesheet) go to caQtDM-only Qt keys, not to IR props: the pinned IR
# frame declares only shape and shadow, so the adapter's ``_frame`` turns the background into a filled
# rectangle and warns the edge colour. The ``frame`` registry entry does not map these keys, so
# the mapping lives here.
_FRAME_COLOUR_KEYS = {"backgroundColor": FRAME_BACKGROUND, "foregroundColor": FRAME_FOREGROUND}


def _definition(node: SourceNode):
    if node.registry_id:
        return _registry.by_id(node.registry_id)
    return _registry.by_qt_class(node.qt_class) if node.qt_class else None


def qt_key(node: SourceNode, ir_name: str) -> str | None:
    """The Qt prop of the node's registry entry that becomes IR prop ``ir_name`` (``backgroundColor``
    is ``caFrameBackground`` on a caQtDM frame); ``None`` when the entry has none."""
    if node.registry_id == "frame" and ir_name in _FRAME_COLOUR_KEYS:
        return _FRAME_COLOUR_KEYS[ir_name]
    definition = _definition(node)
    if definition is None:
        return None
    for key, entry in definition.qt_prop_map.items():
        target = entry.get("to", key) if isinstance(entry, dict) else str(entry)
        if target == ir_name:
            return key
    return None


def ir_prop_of(node: SourceNode, qt_prop: str) -> str | None:
    """The IR property ``qt_prop`` maps to on the node's target, or ``None`` when it has none."""
    definition = _definition(node)
    entry = definition.qt_prop_map.get(qt_prop) if definition is not None else None
    if entry is None:
        return None
    return entry.get("to", qt_prop) if isinstance(entry, dict) else str(entry)


def _fallback(widget: CaWidget, node: SourceNode, ctx: Context) -> None:
    """The palette colours a ``Default``-mode widget paints with: the ``.ui`` palette's
    roles for its class, else Qt's default palette."""
    palette = _effective_palette(widget, ctx.parent)
    for qt_prop, role in zip(("foregroundColor", "backgroundColor"), _DEFAULT_ROLES.get(widget.cls, _BASE_ROLES)):
        # The registry key the colour reaches the IR by: the prop's own name, else a caQtDM-only key
        # (``caBackgroundColor`` on a pv-checkbox, the box's palette Base).
        target = qt_prop if ir_prop_of(node, qt_prop) is not None else qt_key(node, qt_prop)
        if target is not None:
            node.qt_props[target] = palette.get(role) or QT_DEFAULT_PALETTE[role]


def _toggle_box(widget: CaWidget, node: SourceNode, ctx: Context) -> None:
    """A Static caToggleButton whose lowerer set no box colour draws its box on the palette Base."""
    target = qt_key(node, "backgroundColor")
    if target is not None and target not in node.qt_props:
        node.qt_props[target] = _effective_palette(widget, ctx.parent).get("Base") or QT_DEFAULT_PALETTE["Base"]


def _recoloured(widget: CaWidget) -> tuple[str, ...]:
    if widget.cls in _READOUTS:
        handling = _enum(widget.props.get("alarmHandling"), "onForeground")
        return ("backgroundColor",) if handling == "onBackground" else ("foregroundColor",)
    return _RECOLOURED[widget.cls]


def _channel(widget: CaWidget, node: SourceNode, ctx: Context) -> str | None:
    address = node.qt_props.get("channel")
    if isinstance(address, str) and address:
        return address
    text = widget.props.get("channel")
    if not isinstance(text, str) or not text.strip():
        return None
    warnings: list[str] = []
    address = ctx.channel(text, warnings)
    for message in warnings:
        _warn(node, message)
    return address


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return None


def _user_limits(widget: CaWidget) -> bool:
    """True when the widget's alarm state is the user-limit check rather than the severity."""
    props = widget.props
    if widget.cls in _READOUTS:
        return _enum(props.get("limitsMode"), "Channel") in _USER_LIMITS
    if widget.cls == "caThermo":
        key = "limitsMode" if "limitsMode" in props else "displayLimits"
        return _enum(props.get(key), "Channel") in _USER_LIMITS
    if widget.cls == "caSlider":
        legacy = _enum(props.get("limitsMode"), "Channel")
        modes = {_enum(props.get("lowLimitMode"), legacy), _enum(props.get("highLimitMode"), legacy)}
        return modes <= _USER_LIMITS
    return False


def _format(number: float) -> str:
    return str(int(number)) if number == int(number) else repr(number)


def _alarm(widget: CaWidget, node: SourceNode, mode: str, ctx: Context) -> None:
    targets = [(qt_prop, ir_prop_of(node, qt_prop)) for qt_prop in _recoloured(widget)]
    targets = [(qt_prop, ir_prop) for qt_prop, ir_prop in targets if ir_prop is not None]
    if not targets:
        _warn(node, NO_TARGET_WARNING.format(widget=widget.name, mode=mode, target=node.registry_id))
        return
    address = _channel(widget, node, ctx)
    if address is None:
        _warn(node, NO_CHANNEL_WARNING.format(widget=widget.name, mode=mode))
        return
    if _user_limits(widget):
        default_low, default_high = _DEFAULT_LIMITS.get(widget.cls, (None, None))
        low = _number(widget.props.get("minValue", default_low))
        high = _number(widget.props.get("maxValue", default_high))
        if low is None or high is None:
            _warn(node, USER_LIMITS_WARNING.format(widget=widget.name, mode=mode))
            return
        low, high = min(low, high), max(low, high)
        outside = f"({{0}} < {_format(low)}) or ({{0}} > {_format(high)})"
        conditions = [(outside, ALARM_COLOURS[2])]
        name, default_of = "alarm color (user limits)", lambda _qt: ALARM_COLOURS[0]
    else:
        if is_soft_channel(address):
            # A soft or internal channel never carries a severity, so caQtDM shows it NO_ALARM
            # (mutexKnobData.cpp:323-343 sets value and connection only; internal_channel.cpp:554-560;
            # cabytecontroller.cpp:204-232 paints NO_ALARM green): the alarm colour is fixed.
            if widget.cls == "caLed":
                node.qt_props["states"] = []
            recoloured = {ir_prop for _, ir_prop in targets}
            node.rules[:] = [rule for rule in node.rules if rule.target_property not in recoloured]
            for qt_prop, _ir in targets:
                node.qt_props[qt_prop] = ALARM_COLOURS[0]
            return
        if not is_gateway_channel(address):
            _warn(node, NO_SEVERITY_WARNING.format(widget=widget.name, mode=mode, channel=address))
            return
        conditions = [(f"severity({{0}})=={level}", colour) for level, colour in ALARM_COLOURS.items()]
        if widget.cls not in _READOUTS or mode == "Alarm_Static":
            conditions.append(("severity({0})==3", INVALID_COLOUR))
        name, default_of = "alarm color", lambda qt: node.qt_props.get(qt, _FALLBACK.get(qt, ALARM_DEFAULT))
    if widget.cls == "caLed":
        node.qt_props["states"] = []
    # The alarm colour replaces whatever a lowerer drove the property with (caLed's value rule).
    recoloured = {ir_prop for _, ir_prop in targets}
    node.rules[:] = [rule for rule in node.rules if rule.target_property not in recoloured]
    for qt_prop, ir_prop in targets:
        node.rules.append(
            RuleSpec(
                target_property=ir_prop,
                name=name,
                pvs=[(address, True)],
                conditions=list(conditions),
                default=default_of(qt_prop),
            )
        )


# Qt::gray (cameter.cpp:89): the baseColor of a caMeter whose .ui has none.
METER_BASE = "#a0a0a4"
_METER_COLOUR_PROPS = ("baseColor", "scaleDefaultColor", "scaleColor")


def _meter(widget: CaWidget, node: SourceNode, mode: str) -> None:
    """A caMeter's colours: caQtDM paints ``colorTheme(c)`` (cameter.cpp:312-327), where ``c`` is
    ``baseColor.darker(150)`` in every connected Static state and the severity colour in the alarm
    mode (setAlarmColors, cameter.cpp:363-399). The face (Base) is ``c``, the surround (Window)
    ``c.darker(150)``, the scale (Text) ``c.darker(200).lighter(800)`` unless ``scaleDefaultColor`` is
    false, when it is the fixed ``scaleColor``. The value text is ``baseColor.darker(200).lighter(800)``,
    whatever the mode, or the fixed ``scaleColor`` (cameter.cpp:196-200). The alarm mode is the meter's
    ``alarmSensitive``, which draws the face and surround from the severity; every alarm colour's
    scale shade is the same, so the scale is stated. NOTCONNECTED (a white face) is the viewer's
    disconnected look."""
    base = widget.props.get("baseColor")
    base = base if isinstance(base, str) and base.startswith("#") else METER_BASE
    scale = widget.props.get("scaleColor")
    fixed = scale if widget.props.get("scaleDefaultColor") is False and isinstance(scale, str) else None
    if mode.startswith("Alarm"):
        node.qt_props["caAlarmSensitive"] = True
        face: tuple[str, tuple[tuple[str, int], ...]] = (ALARM_COLOURS[0], ())
    else:
        # Chained from baseColor, as QColor keeps 16-bit components between the shades.
        face = (base, (("darker", 150),))
        node.qt_props["caFaceColor"] = qt_shade(base, *face[1])
        node.qt_props["backgroundColor"] = qt_shade(base, *face[1], ("darker", 150))
    node.qt_props["foregroundColor"] = fixed or qt_shade(face[0], *face[1], ("darker", 200), ("lighter", 800))
    node.qt_props["caValueColor"] = fixed or qt_shade(base, ("darker", 200), ("lighter", 800))
    node.dropped_props[:] = [key for key in node.dropped_props if key not in _METER_COLOUR_PROPS]


# Qt's QColor::darker / lighter (qcolor.cpp, Qt 5.15): HSV with 16-bit components, the value scaled
# by an integer division; lighter takes any value above the maximum out of the saturation. A chain of
# them keeps the 16-bit components between steps, so :func:`qt_shade` applies a whole chain.
_U16 = 0xFFFF


def _qround(number: float) -> int:
    """Qt's qRound: halves round away from zero (Python's round() rounds them to even)."""
    return int(number + 0.5) if number >= 0 else int(number - 0.5)


def _to_hsv16(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    r, g, b = (component / _U16 for component in rgb)
    high, low = max(r, g, b), min(r, g, b)
    delta = high - low
    value = _qround(high * _U16)
    if delta == 0:
        return _U16, 0, value
    if r == high:
        hue = (g - b) / delta
    elif g == high:
        hue = 2 + (b - r) / delta
    else:
        hue = 4 + (r - g) / delta
    hue *= 60
    if hue < 0:
        hue += 360
    return _qround(hue * 100), _qround(delta / high * _U16), value


def _from_hsv16(hue: int, sat: int, value: int) -> tuple[int, int, int]:
    if sat == 0 or hue == _U16:
        return value, value, value
    h = 0.0 if hue == 36000 else hue / 6000
    s_, v = sat / _U16, value / _U16
    i = int(h)
    f = h - i
    p, q, t = v * (1 - s_), v * (1 - s_ * f), v * (1 - s_ * (1 - f))
    rgb = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i]
    return tuple(_qround(component * _U16) for component in rgb)  # type: ignore[return-value]


def qt_shade(colour: str, *steps: tuple[str, int]) -> str:
    """``QColor(colour)`` through a chain of ``("darker" | "lighter", factor)`` steps (factors of at
    least 100): ``qt_shade(c, ("darker", 200), ("lighter", 800))`` is
    ``QColor(c).darker(200).lighter(800)``, as ``#rrggbb``, or ``#rrggbbaa`` keeping the alpha of a
    ``#rrggbbaa`` colour (Qt's shades never change it)."""
    rgb = tuple(int(colour[i : i + 2], 16) * 257 for i in (1, 3, 5))
    for kind, factor in steps:
        hue, sat, value = _to_hsv16(rgb)  # type: ignore[arg-type]
        if kind == "darker":
            value = value * 100 // factor
        else:
            value = factor * value // 100
            if value > _U16:
                sat = max(0, sat - (value - _U16))
                value = _U16
        rgb = _from_hsv16(hue, sat, value)
    # QColor::name(): each 16-bit component rounded to 8 bits (qt_div_257).
    return "#" + "".join(f"{(c + 128 - ((c + 128) >> 8)) >> 8:02x}" for c in rgb) + colour[7:9]


# --------------------------------------------------------------------------
# Qt stylesheets (backgrounds only)
# --------------------------------------------------------------------------
# The CSS/SVG colour names caQtDM screens use in stylesheets (Qt accepts every SVG name).
_CSS_NAMES = {
    "black": "#000000",
    "white": "#ffffff",
    "red": "#ff0000",
    "green": "#008000",
    "lime": "#00ff00",
    "blue": "#0000ff",
    "yellow": "#ffff00",
    "cyan": "#00ffff",
    "magenta": "#ff00ff",
    "gray": "#808080",
    "grey": "#808080",
    "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3",
    "darkgray": "#a9a9a9",
    "darkgrey": "#a9a9a9",
    "silver": "#c0c0c0",
    "navy": "#000080",
    "darkblue": "#00008b",
    "lightblue": "#add8e6",
    "orange": "#ffa500",
    "wheat": "#f5deb3",
    "cornsilk": "#fff8dc",
    "lightyellow": "#ffffe0",
    "beige": "#f5f5dc",
    "ivory": "#fffff0",
    "khaki": "#f0e68c",
    "darkgreen": "#006400",
    "lightgreen": "#90ee90",
    "pink": "#ffc0cb",
    "brown": "#a52a2a",
}
_RULE_RE = re.compile(r"([^{};]*)\{([^{}]*)\}")
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_RGB_RE = re.compile(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+(?:\.\d+)?)\s*)?\)$")
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
BACKGROUND_KEYS = ("background", "background-color")


def parse_stylesheet(text: str) -> list[tuple[list[str], dict[str, str]]]:
    """A Qt stylesheet -> ``(selectors, declarations)`` per rule, comments removed.

    Declarations outside any rule (a widget's own bare ``background: red``) form a rule with
    no selector, ``[""]``.
    """
    text = _COMMENT_RE.sub("", text or "")
    rules: list[tuple[list[str], dict[str, str]]] = []
    rest = _RULE_RE.sub(" ", text)
    if rest.strip():
        rules.append(([""], _declarations(rest)))
    for match in _RULE_RE.finditer(text):
        selectors = [" ".join(part.split()) for part in match.group(1).split(",")]
        rules.append((selectors, _declarations(match.group(2))))
    return [rule for rule in rules if rule[1]]


def _declarations(body: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for part in body.split(";"):
        if ":" in part:
            key, value = part.split(":", 1)
            if key.strip():
                found[key.strip().lower()] = value.strip()
    return found


def css_colour(value: str) -> str | None:
    """A stylesheet colour (``rgb()``, ``rgba()``, ``#rrggbb`` or an SVG name) -> hex; else ``None``."""
    value = value.strip().lower()
    if value in _CSS_NAMES:
        return _CSS_NAMES[value]
    match = _HEX_RE.match(value)
    if match:
        return "#" + match.group(1)
    match = _RGB_RE.match(value)
    if match:
        r, g, b = (min(255, int(match.group(i))) for i in (1, 2, 3))
        alpha = match.group(4)
        hex_rgb = f"#{r:02x}{g:02x}{b:02x}"
        if alpha is None:
            return hex_rgb
        # Qt reads an integer alpha as 0-255 and a fraction as 0-1.
        a = float(alpha)
        a_int = max(0, min(255, round(a * 255) if "." in alpha else int(a)))
        return hex_rgb if a_int == 255 else f"{hex_rgb}{a_int:02x}"
    return None


def rule_background(declarations: dict[str, str]) -> str | None:
    """The colour of a rule's ``background``/``background-color``; ``None`` when absent or not a colour."""
    for key in BACKGROUND_KEYS:
        if key in declarations:
            colour = css_colour(declarations[key])
            if colour is not None:
                return colour
    return None


# --------------------------------------------------------------------------
# Qt stylesheet and palette cascade
# --------------------------------------------------------------------------
# Each class's Qt base class, so a type selector matches its subclasses as Qt's does. caQtDM
# classes from the caQtDM_QtControls headers at bf3df34 (calineedit.h:34 ``caLineEdit : public
# QLineEdit``, camessagebutton.h:37 ``caMessageButton : public EPushButton``, epushbutton.h:35
# ``EPushButton : public QPushButton``, esimplelabel.h:55, calabel.h:32, cacalc.h:39, enumeric.h:51,
# canumeric.h:33, snumeric.h:53, caspinbox.h:33, eapplynumeric.h:43, caapplynumeric.h:32,
# cacartesianplot.h:63 and castripplot.h:75 ``: public QwtPlot``, cameter.h:46, caclock.h:41,
# caslider.h:43, cathermo.h:41 with qwt_thermo_marker_61.h:80, caled.h:33, eled.h:45, cabitnames.h:32,
# eflag.h:48, cagauge.h:31/53/112, egauge.h:53, carelateddisplay.h:33, cashellcommand.h:32,
# camimedisplay.h:40, carowcolmenu.h:38); Qwt 6.2's from its constructors (qwt_dial.cpp:124-125,
# qwt_abstract_slider.cpp:91-92, qwt_abstract_scale.cpp:57-58, qwt_analog_clock.h:43) and its
# headers (qwt_plot.h ``QwtPlot : public QFrame``, qwt_slider.h ``QwtSlider : public
# QwtAbstractSlider``). A class not listed is a QWidget.
QT_BASES: dict[str, str] = {
    "QFrame": "QWidget",
    "QLabel": "QFrame",
    "QAbstractScrollArea": "QFrame",
    "QScrollArea": "QAbstractScrollArea",
    "QTextEdit": "QAbstractScrollArea",
    "QTextBrowser": "QTextEdit",
    "QPlainTextEdit": "QAbstractScrollArea",
    "QAbstractItemView": "QAbstractScrollArea",
    "QListView": "QAbstractItemView",
    "QListWidget": "QListView",
    "QTableView": "QAbstractItemView",
    "QTableWidget": "QTableView",
    "QStackedWidget": "QFrame",
    "QToolBox": "QFrame",
    "QAbstractButton": "QWidget",
    "QPushButton": "QAbstractButton",
    "QToolButton": "QAbstractButton",
    "QCheckBox": "QAbstractButton",
    "QRadioButton": "QAbstractButton",
    "QAbstractSpinBox": "QWidget",
    "QSpinBox": "QAbstractSpinBox",
    "QDoubleSpinBox": "QAbstractSpinBox",
    "QAbstractSlider": "QWidget",
    "QSlider": "QAbstractSlider",
    "QScrollBar": "QAbstractSlider",
    "QwtPlot": "QFrame",
    "QwtAbstractScale": "QWidget",
    "QwtAbstractSlider": "QwtAbstractScale",
    "QwtDial": "QwtAbstractSlider",
    "QwtAnalogClock": "QwtDial",
    "QwtSlider": "QwtAbstractSlider",
    "QwtThermoMarker": "QwtAbstractScale",
    "ESimpleLabel": "QLabel",
    "EPushButton": "QPushButton",
    "ENumeric": "QFrame",
    "SNumeric": "QFrame",
    "caLabel": "ESimpleLabel",
    "caCalc": "ESimpleLabel",
    "genSoftPV": "ESimpleLabel",
    "wmSignalPropagator": "ESimpleLabel",
    "caLineEdit": "QLineEdit",
    "caTextEntry": "caLineEdit",
    "caMessageButton": "EPushButton",
    "caMenu": "QComboBox",
    "caToggleButton": "QCheckBox",
    "caFrame": "QFrame",
    "caNumeric": "ENumeric",
    "caSpinbox": "SNumeric",
    "caApplyNumeric": "EApplyNumeric",
    "caMultiLineString": "QPlainTextEdit",
    "caTable": "QTableWidget",
    "caWaveTable": "QTableWidget",
    "caAlarmLog": "QTableView",
    "caStripPlot": "QwtPlot",
    "caCartesianPlot": "QwtPlot",
    "caMeter": "QwtDial",
    "caClock": "QwtAnalogClock",
    "caSlider": "QwtSlider",
    "caThermo": "QwtThermoMarker",
    "caLed": "ELed",
    "caBitnames": "EFlag",
    "caLinearGauge": "caAbstractGauge",
    "caCircularGauge": "caAbstractGauge",
    "caAbstractGauge": "EAbstractGauge",
    "caRelatedDisplay": "caRowColMenu",
    "caShellCommand": "caRowColMenu",
    "caMimeDisplay": "caRowColMenu",
}
# Parts a caQtDM class draws with plain Qt child widgets: a rule for the part's type styles
# the widget's node (cachoice.cpp:157-163 styles its QPushButtons; carowcolmenu.cpp likewise).
PARTS: dict[str, frozenset[str]] = {
    "caChoice": frozenset({"QPushButton"}),
    "caRelatedDisplay": frozenset({"QPushButton"}),
    "caShellCommand": frozenset({"QPushButton"}),
    "caMimeDisplay": frozenset({"QPushButton"}),
    "caScriptButton": frozenset({"QPushButton"}),
}
# The widget kinds whose palette roles they paint with (QPalette documentation): buttons use
# ButtonText/Button, text inputs and item views Text/Base, everything else WindowText/Window
# (Window only when autoFillBackground is set: a plain widget paints no background otherwise).
_BUTTON_KINDS = frozenset({"QAbstractButton", "QComboBox"})
_INPUT_KINDS = frozenset({"QLineEdit", "QTextEdit", "QPlainTextEdit", "QAbstractItemView", "QAbstractSpinBox"})

# Qt's default palette, which caQtDM runs with (it sets no application palette and, unless a
# theme is given, the platform style: caQtDM.cpp:557-575); the Fusion standard palette
# (qfusionstyle.cpp, QFusionStyle::standardPalette). A plain Qt widget paints with these roles
# when no stylesheet or palette sets them.
QT_DEFAULT_PALETTE = {
    "Window": "#efefef",
    "WindowText": "#000000",
    "Button": "#efefef",
    "ButtonText": "#000000",
    "Base": "#ffffff",
    "Text": "#000000",
}
# Plain Qt classes whose node takes the default palette colours: the viewer's own defaults for
# their IR types (a blue button, a themed text colour) are not what Qt draws.
_QT_DEFAULTED = frozenset({"QPushButton", "QToolButton", "QCheckBox", "QRadioButton"})
# QCheckBox and QRadioButton draw their label in WindowText and paint no background
# (QCommonStyle::drawControl, CE_CheckBoxLabel / CE_RadioButtonLabel); a check box's indicator is
# filled with Base, which its pv-checkbox states as backgroundColor.
_LABEL_BUTTONS = frozenset({"QCheckBox", "QRadioButton"})

STYLESHEET_WARNING = "{name}: styleSheet rules not carried: {rules}"
STYLESHEET_NODE_WARNING = "{name}: styleSheet rule {selector} sets {key}, which {target} cannot show; dropped"
# What a node without a registry entry is: the not-converted placeholder the viewer draws.
PLACEHOLDER_TARGET = "the not-converted placeholder"
GRADIENT_WARNING = "{name}: styleSheet gradient {key} of {selector} is drawn as its mean colour {colour}"
PALETTE_WARNING = "{name}: palette role {role} is not carried; a {target} has no {prop}"

_GRADIENT_RE = re.compile(r"^q(?:linear|radial|conical)gradient\((.*)\)$", re.DOTALL)
_STOP_RE = re.compile(r"stop\s*:\s*[\d.]+\s+(rgba?\([^)]*\)|#[0-9a-fA-F]{6}|[A-Za-z]+)")
_PX_RE = re.compile(r"(\d+(?:\.\d+)?)\s*px")
_COMPOUND_RE = re.compile(r"^(\.?[A-Za-z_][\w]*|\*)?((?:#[\w-]+|::[\w-]+|:!?[\w-]+|\[[^\]]*\])*)$")
_PART_RE = re.compile(r"#[\w-]+|::[\w-]+|:!?[\w-]+|\[[^\]]*\]")


def class_chain(cls: str) -> list[str]:
    """``cls`` and its Qt base classes up to ``QWidget``."""
    chain = [cls]
    while chain[-1] != "QWidget":
        chain.append(QT_BASES.get(chain[-1], "QWidget"))
        if len(chain) > 20:
            break
    return chain


@dataclass
class _Compound:
    type: str | None  # None or "*": any widget; ".Cls": exactly Cls
    name: str | None
    sub: str | None
    states: tuple[str, ...]
    attribute: bool

    def matches(self, cls: str, name: str) -> bool:
        if self.attribute:
            return False  # [property="value"] selectors are not evaluated
        if self.type not in (None, "*"):
            if self.type.startswith("."):
                if cls != self.type[1:]:
                    return False
            elif self.type not in class_chain(cls):
                return False
        return self.name is None or self.name == name


@dataclass
class Selector:
    text: str
    compounds: list[tuple[str, _Compound]]  # (combinator to the previous: "", " " or ">", compound)

    @property
    def subject(self) -> _Compound:
        return self.compounds[-1][1]

    def specificity(self) -> tuple[int, int, int]:
        ids = attrs = types = 0
        for _, part in self.compounds:
            ids += part.name is not None
            attrs += len(part.states) + (part.sub is not None) + part.attribute
            types += part.type not in (None, "*")
        return (ids, attrs, types)

    def universal(self) -> bool:
        """True for a selector any widget matches by type (``*``, ``QWidget``, a bare declaration)."""
        subject = self.subject
        return subject.name is None and subject.type in (None, "*", "QWidget")


def parse_selector(text: str) -> Selector | None:
    """A Qt stylesheet selector -> :class:`Selector`; ``None`` when it cannot be read. ``""`` (a
    widget's bare declarations) is the universal selector: Qt applies them to the widget and every
    widget below it."""
    tokens = text.replace(">", " > ").split()
    if not tokens:
        return Selector(text, [("", _Compound(None, None, None, (), False))])
    compounds: list[tuple[str, _Compound]] = []
    combinator = ""
    for token in tokens:
        if token == ">":
            combinator = ">"
            continue
        match = _COMPOUND_RE.match(token)
        if match is None:
            return None
        name = sub = None
        states: list[str] = []
        attribute = False
        for part in _PART_RE.findall(match.group(2) or ""):
            if part.startswith("#"):
                name = part[1:]
            elif part.startswith("::"):
                sub = part[2:]
            elif part.startswith(":"):
                states.append(part[1:])
            else:
                attribute = True
        compounds.append(
            (combinator if compounds else "", _Compound(match.group(1), name, sub, tuple(states), attribute))
        )
        combinator = " "
    return Selector(text, compounds)


def selector_matches(
    selector: Selector, chain: list[tuple[str, str]], subject_types: frozenset[str] = frozenset()
) -> bool:
    """True when ``selector`` matches ``chain[0]`` with ``chain[1:]`` its ancestors (nearest first).

    ``subject_types`` are extra classes the subject answers to (its :data:`PARTS`). The subject's
    sub-control and states are not checked here; a non-subject compound's sub-control is ignored.
    """
    compounds = selector.compounds

    def match_from(ci: int, wi: int) -> bool:
        if ci < 0:
            return True
        combinator = compounds[ci + 1][0] if ci + 1 < len(compounds) else ""
        compound = compounds[ci][1]
        candidates = [wi] if combinator == ">" else range(wi, len(chain))
        for index in candidates:
            if index >= len(chain):
                break
            cls, name = chain[index]
            if compound.matches(cls, name) and match_from(ci - 1, index + 1):
                return True
        return False

    cls, name = chain[0]
    subject = compounds[-1][1]
    if not subject.matches(cls, name) and not any(subject.matches(part, "") for part in subject_types):
        return False
    return match_from(len(compounds) - 2, 1)


def gradient_colour(value: str) -> str | None:
    """A ``qlineargradient``/``qradialgradient``/``qconicalgradient`` -> the mean of its stops."""
    match = _GRADIENT_RE.match(value.strip().lower())
    if match is None:
        return None
    stops = [css_colour(stop) for stop in _STOP_RE.findall(match.group(1))]
    stops = [stop for stop in stops if stop is not None]
    if not stops:
        return None
    channels = [[int(stop[i : i + 2], 16) for i in (1, 3, 5)] for stop in stops]
    mean = [round(sum(c[i] for c in channels) / len(channels)) for i in range(3)]
    return "#" + "".join(f"{v:02x}" for v in mean)


def declaration_value(key: str, value: str) -> tuple[str, Any, bool] | None:
    """A colour-carrying declaration -> ``(qt prop, value, is_gradient)``; ``None`` when it carries none.

    ``color`` is the foreground, ``background``/``background-color`` the background (a gradient
    becomes its mean colour), ``border-color`` (first colour) and the colour of a ``border``
    shorthand the border colour, ``border-width`` the border width in pixels.
    """
    if key == "color":
        colour = css_colour(value)
        return ("foregroundColor", colour, False) if colour else None
    if key in BACKGROUND_KEYS:
        colour = css_colour(value)
        if colour is not None:
            return ("backgroundColor", colour, False)
        colour = gradient_colour(value)
        return ("backgroundColor", colour, True) if colour else None
    if key == "border-color":
        colour = css_colour(value.split(")")[0] + ")" if value.strip().startswith("rgb") else value.split()[0])
        return ("borderColor", colour, False) if colour else None
    if key == "border-width":
        match = _PX_RE.match(value.strip())
        return ("borderWidth", float(match.group(1)), False) if match else None
    return None


def _border_parts(value: str) -> list[tuple[str, Any]]:
    """A ``border`` shorthand (``2px solid black``) -> its width and colour props."""
    found: list[tuple[str, Any]] = []
    match = _PX_RE.search(value)
    if match:
        found.append(("borderWidth", float(match.group(1))))
    rgb = re.search(r"rgba?\([^)]*\)", value)
    tokens = [rgb.group(0)] if rgb else value.split()
    for token in tokens:
        colour = css_colour(token)
        if colour is not None:
            found.append(("borderColor", colour))
            break
    return found


# ``(id(owner), rule index, selector, css key)`` of a declaration some node carries.
Carried = tuple[int, int, str, str]
_STATE_FREE = frozenset({"enabled", "active", "!disabled"})


def sheet_rules(widget: CaWidget) -> list[tuple[list[str], dict[str, str]]]:
    text = widget.props.get("styleSheet")
    return parse_stylesheet(text) if isinstance(text, str) else []


def takes_sheet_colour(widget: CaWidget, node: SourceNode, qt_prop: str) -> bool:
    """Whether a stylesheet or palette colour reaches ``widget``'s ``qt_prop`` in caQtDM.

    A plain Qt widget: always (a stylesheet beats the palette, the palette the style default).
    A caQtDM class with a colour mode: only in ``Default``/``Alarm_Default``, where it clears its
    own sheet and takes the inherited colours (camessagebutton.cpp:69-76, calineedit.cpp:180-194,
    calabel.cpp:59-66); in ``Static``/``Alarm``/``Alarm_Static`` it sets its own widget stylesheet
    from its colour properties, and a widget's own sheet beats every ancestor's.
    Any other caQtDM class: only a colour its lowerer did not already set from the ``.ui``.
    """
    if widget.cls in DEFAULT_MODES:
        mode = _enum(widget.props.get("colorMode", widget.props.get("colMode")), DEFAULT_MODES[widget.cls])
        return mode in ("Default", "Alarm_Default")
    if widget.cls in CAQTDM_CLASSES:
        return qt_prop not in node.qt_props
    return True


def _ancestry(widget: CaWidget, parents: dict[int, CaWidget]) -> list[tuple[str, str, CaWidget | None]]:
    """``widget`` and its ancestors, nearest first, with the children Qt inserts: a QTabWidget's
    pages sit in its ``QStackedWidget``, a QScrollArea's content in its viewport ``QWidget``."""
    chain: list[tuple[str, str, CaWidget | None]] = []
    current: CaWidget | None = widget
    while current is not None:
        chain.append((current.cls, current.name, current))
        parent = parents.get(id(current))
        if parent is not None and parent.cls == "QTabWidget":
            chain.append(("QStackedWidget", "qt_tabwidget_stackedwidget", None))
        elif parent is not None and parent.cls == "QScrollArea":
            chain.append(("QWidget", "qt_scrollarea_viewport", None))
        current = parent
    return chain


def _effective_palette(widget: CaWidget, parents: dict[int, CaWidget]) -> dict[str, str]:
    """The widget's palette roles: its own over its parent's (Qt propagates a set role down)."""
    lineage = []
    current: CaWidget | None = widget
    while current is not None:
        lineage.append(current)
        current = parents.get(id(current))
    found: dict[str, str] = {}
    for item in reversed(lineage):
        found.update(item.palette)
    return found


def _palette_roles(widget: CaWidget) -> tuple[str, str | None]:
    """(foreground role, background role) the widget paints with; ``None``: no background painted."""
    if widget.cls == "caToggleButton":
        return "Text", "Base"  # caQtDM paints it in palette Text on Base (catogglebutton.cpp:210-225)
    if widget.cls == "QCheckBox":
        return "WindowText", "Base"  # the indicator box is filled with Base (Fusion PE_IndicatorCheckBox)
    if widget.cls == "QRadioButton" and widget.props.get("autoFillBackground") is True:
        return "WindowText", "Window"  # QWidget fills its rect with Window before the button paints
    if widget.cls in _LABEL_BUTTONS:
        return "WindowText", None
    chain = set(class_chain(widget.cls))
    if chain & _BUTTON_KINDS:
        return "ButtonText", "Button"
    if chain & _INPUT_KINDS:
        return "Text", "Base"
    return "WindowText", ("Window" if widget.props.get("autoFillBackground") is True else None)


class _Sheet:
    def __init__(self, owner: CaWidget) -> None:
        self.owner = owner
        self.rules: list[tuple[int, Selector | None, str, dict[str, str]]] = []
        for index, (selectors, declarations) in enumerate(sheet_rules(owner)):
            for text in selectors:
                self.rules.append((index, parse_selector(text), text, declarations))


def run_stylesheets(ctx: Context, screen_warnings: list[str], carried: set[Carried]) -> None:
    """Carry every stylesheet and palette colour onto the nodes it reaches, warn the rest.

    For each lowered widget and each colour prop its node's registry entry has
    (``foregroundColor``, ``backgroundColor``, ``borderColor``, ``borderWidth``), Qt's cascade
    picks the value: the nearest stylesheet (the widget's own, then each ancestor's — a widget's
    own sheet beats an inherited one whatever the specificity) with a matching rule, by
    specificity then order within it; else the palette (``WindowText``/``Text``/``ButtonText`` the
    foreground, ``Window``/``Base``/``Button`` the background, the widget's own roles over its
    parent's); else the lowered value stays. A rule with a state (``:hover``) or a sub-control
    (``::tab``, except the tab bar's, see :func:`_tab_colours`) is not carried. Whether a caQtDM
    class takes the colour at all is :func:`takes_sheet_colour`. A declaration no node carries is
    listed on its sheet's owner (the screen for the window and its central widget).
    """
    parents = ctx.parent
    sheets: dict[int, _Sheet] = {}
    for widget in [ctx.screen.root, *_walk(ctx.screen.root)]:
        if isinstance(widget.props.get("styleSheet"), str) and widget.props["styleSheet"].strip():
            sheets[id(widget)] = _Sheet(widget)
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None:
            continue
        chain = _ancestry(widget, parents)
        owners = [sheets[id(item)] for _, _, item in chain if item is not None and id(item) in sheets]
        if widget.cls == "QTabWidget":
            _tab_colours(widget, node, chain, owners, carried)
        border: dict[str, Any] | None = (
            {}
            if widget.cls in PUSH_BUTTON_CLASSES and _takes_sheet_border(widget) and _frame_targets(node) == [node]
            else None
        )
        styled = _cascade(widget, node, chain, owners, carried, border) if owners else set()
        if border:
            ctx.sheet_borders[id(node)] = border
        _palette(widget, node, parents, styled)
    for sheet in sheets.values():
        dropped: dict[str, list[str]] = {}
        for index, _selector, text, declarations in sheet.rules:
            for key in declarations:
                if (id(sheet.owner), index, text, key) not in carried:
                    dropped.setdefault(text or "<own>", [])
                    if key not in dropped[text or "<own>"]:
                        dropped[text or "<own>"].append(key)
        if not dropped:
            continue
        rules = ", ".join(f"{selector} {{{', '.join(keys)}}}" for selector, keys in dropped.items())
        node = ctx.nodes.get(id(sheet.owner))
        target = node.warnings if node is not None else screen_warnings
        message = STYLESHEET_WARNING.format(name=sheet.owner.label, rules=rules)
        if message not in target:
            target.append(message)


def _cascade(
    widget: CaWidget,
    node: SourceNode,
    chain,
    owners: list[_Sheet],
    carried: set[Carried],
    border: dict[str, Any] | None = None,
) -> set[str]:
    """Apply the winning stylesheet value of each colour prop; the props a stylesheet decides.

    ``border`` (a push button a ``.ui`` stylesheet border reaches, :func:`_takes_sheet_border`) collects
    the winning ``borderColor``, ``borderWidth`` and ``borderStyle`` for :func:`button_frames` instead
    of warning that the button node has no border prop."""
    plain_chain = [(cls, name) for cls, name, _ in chain]
    parts = PARTS.get(widget.cls, frozenset())
    chosen: dict[str, tuple[Any, _Sheet, int, str, str, bool, Selector]] = {}
    for sheet in owners:  # nearest first
        best: dict[str, tuple[tuple, Any, int, str, str, bool, Selector]] = {}
        for order, (index, selector, text, declarations) in enumerate(sheet.rules):
            if selector is None or selector.subject.sub is not None:
                continue
            if set(selector.subject.states) - _STATE_FREE:
                continue
            if not selector_matches(selector, plain_chain, parts):
                continue
            rank = (selector.specificity(), order)
            for key, value in declarations.items():
                values: list[tuple[str, Any, bool]] = []
                if key == "border":
                    values = [(prop, v, False) for prop, v in _border_parts(value)]
                else:
                    found = declaration_value(key, value)
                    if found is not None:
                        values = [found]
                style = _border_style(key, value) if border is not None else None
                if style is not None:
                    values.append(("borderStyle", style, False))
                for qt_prop, v, gradient in values:
                    if qt_prop not in best or rank >= best[qt_prop][0]:
                        best[qt_prop] = (rank, v, index, text, key, gradient, selector)
        for qt_prop, (_rank, v, index, text, key, gradient, selector) in best.items():
            if qt_prop not in chosen:
                chosen[qt_prop] = (v, sheet, index, text, key, gradient, selector)
    for qt_prop, (value, sheet, index, text, key, gradient, selector) in chosen.items():
        target = qt_key(node, qt_prop)
        if border is not None and qt_prop in _BORDER_PROPS and target is None:
            border[qt_prop] = value
            carried.add((id(sheet.owner), index, text, key))
            continue
        if not takes_sheet_colour(widget, node, target or qt_prop):
            continue
        if target is None:
            if not selector.universal():
                _warn(
                    node,
                    STYLESHEET_NODE_WARNING.format(
                        name=widget.label, selector=text or "<own>", key=key, target=_sheet_target(node)
                    ),
                )
            continue
        node.qt_props[target] = value
        carried.add((id(sheet.owner), index, text, key))
        if gradient:
            _warn(node, GRADIENT_WARNING.format(name=widget.label, key=key, selector=text or "<own>", colour=value))
    return set(chosen)


def _sheet_target(node: SourceNode) -> str:
    """What draws ``node``, for a warning: ``a <registry id>``, or the placeholder when it has none."""
    kind = node.registry_id or node.qt_class
    return f"a {kind}" if kind and node.placeholder_reason is None else PLACEHOLDER_TARGET


def _palette(widget: CaWidget, node: SourceNode, parents: dict[int, CaWidget], styled: set[str]) -> None:
    """Carry the palette colours a widget paints with; a plain button takes Qt's default palette."""
    palette = _effective_palette(widget, parents)
    fg_role, bg_role = _palette_roles(widget)
    for role, qt_prop in ((fg_role, "foregroundColor"), (bg_role, "backgroundColor")):
        if role is None or qt_prop in styled:
            continue  # a stylesheet beats the palette
        if role not in palette:
            _qt_default(widget, node, role, qt_prop)
            continue
        target = qt_key(node, qt_prop)
        if not takes_sheet_colour(widget, node, target or qt_prop):
            continue
        if target is None:
            if role in widget.palette:
                _warn(
                    node,
                    PALETTE_WARNING.format(
                        name=widget.label, role=role, target=node.registry_id or node.qt_class, prop=qt_prop
                    ),
                )
            continue
        node.qt_props[target] = palette[role]


def _qt_default(widget: CaWidget, node: SourceNode, role: str, qt_prop: str) -> None:
    """Qt's default palette colour for ``role`` on a plain button whose ``.ui`` sets none."""
    if widget.cls not in _QT_DEFAULTED or role not in QT_DEFAULT_PALETTE:
        return
    if qt_prop == "backgroundColor" and widget.props.get("flat") is True:
        return  # a flat push button paints no bevel or fill
    target = qt_key(node, qt_prop)
    if target is not None and target not in node.qt_props:
        node.qt_props[target] = QT_DEFAULT_PALETTE[role]


def _tab_colours(widget: CaWidget, node: SourceNode, chain, owners: list[_Sheet], carried: set[Carried]) -> None:
    """``QTabBar::tab`` (deselected) and ``QTabBar::tab:selected`` backgrounds -> the ``tabs``
    node's ``deselectedColor``/``selectedColor`` (tests.ui L24-45). The bar is the tab
    widget's own child, so the cascade runs as for a QTabBar under it."""
    bar_chain = [("QTabBar", "qt_tabwidget_tabbar")] + [(cls, name) for cls, name, _ in chain]
    for qt_prop, states in (("deselectedColor", ()), ("selectedColor", ("selected",))):
        if ir_prop_of(node, qt_prop) is None:
            continue
        for sheet in owners:
            best = None
            for order, (index, selector, text, declarations) in enumerate(sheet.rules):
                if selector is None or selector.subject.sub != "tab" or tuple(selector.subject.states) != states:
                    continue
                if not selector_matches(selector, bar_chain):
                    continue
                for key in BACKGROUND_KEYS:
                    if key in declarations:
                        found = declaration_value(key, declarations[key])
                        if found is not None and (best is None or (selector.specificity(), order) >= best[0]):
                            best = ((selector.specificity(), order), found, index, text, key)
            if best is not None:
                _, (_, colour, gradient), index, text, key = best
                node.qt_props[qt_prop] = colour
                carried.add((id(sheet.owner), index, text, key))
                if gradient:
                    _warn(node, GRADIENT_WARNING.format(name=widget.label, key=key, selector=text, colour=colour))
                break


# --------------------------------------------------------------------------
# Push-button frames
# --------------------------------------------------------------------------
# The classes Qt draws as push buttons and the front end lowers to a button: a plain QPushButton and the
# caQtDM buttons, each a QPushButton (camessagebutton.h:42, carowcolmenu.cpp:110-176 EPushButton and
# ImagePushButton for caRelatedDisplay and caShellCommand, cascriptbutton.cpp:28). caToggleButton is a
# check box and caMenu a combo box; caChoice's buttons are one pv-radio-group node, which an outline would
# frame as a whole (its per-button border is the node's buttonBorderColor); a QToolButton is not converted
# (a placeholder).
PUSH_BUTTON_CLASSES = frozenset(
    {"QPushButton", "caMessageButton", "caRelatedDisplay", "caShellCommand", "caScriptButton"}
)
# The node types a push button lowers to; a Row/Column caRelatedDisplay is a group of the last.
_BUTTON_TYPES = frozenset({"regular-button", "pv-button", "related-display-button", "shell-command-button"})
# The frame's width in px and its shade of the button colour: QPalette::Dark, button.darker(200), the
# shade Qt's palette derives for a button colour's edge (QPalette(const QColor &button)).
BUTTON_FRAME_WIDTH = 1
BUTTON_FRAME_SHADE = ("darker", 200)
# caMessageButton outside Default: a 3 px outset border in its background darker(150)
# (camessagebutton.cpp:82-87, 111).
MESSAGE_FRAME_WIDTH = 3
# The border colour caQtDM's own button sheets draw: the background darker(150) (camessagebutton.cpp:111,
# carowcolmenu.cpp:228, cascriptbutton.cpp:109).
OUTSET_FRAME_SHADE = ("darker", 150)
# The stylesheet border props the cascade collects for a push button (:func:`_cascade`).
_BORDER_PROPS = ("borderColor", "borderWidth", "borderStyle")
_BORDER_STYLES = frozenset(
    {
        "none",
        "hidden",
        "solid",
        "dashed",
        "dotted",
        "double",
        "groove",
        "ridge",
        "inset",
        "outset",
        "dot-dash",
        "dot-dot-dash",
    }
)
_HEX_COLOUR_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")


def _takes_sheet_border(widget: CaWidget) -> bool:
    """Whether a ``.ui`` stylesheet border reaches the push button ``widget`` draws.

    A plain QPushButton: always. caMessageButton: only in colorMode Default, where it
    clears its own sheet (camessagebutton.cpp:71-76). caScriptButton: unless the ``.ui`` sets its
    colours, which put its own sheet on it (cascriptbutton.cpp:83-97, 105-118). caRelatedDisplay and
    caShellCommand: never, each cell carries its own sheet (carowcolmenu.cpp:315-400).
    """
    if widget.cls == "QPushButton":
        return True
    if widget.cls == "caMessageButton":
        return _enum(widget.props.get("colorMode", widget.props.get("colMode")), DEFAULT_MODES[widget.cls]) in (
            "Default",
            "Alarm_Default",
        )
    if widget.cls == "caScriptButton":
        return not ("foreground" in widget.props or "background" in widget.props)
    return False


def _border_style(key: str, value: str) -> str | None:
    """The border style a ``border-style`` or ``border`` declaration sets (its first style word)."""
    if key not in ("border", "border-style"):
        return None
    for token in value.lower().split():
        if token in _BORDER_STYLES:
            return token
    if key == "border" and value.strip() in ("0", "0px"):
        return "none"
    return None


def _node_type(node: SourceNode) -> str | None:
    definition = _definition(node)
    return definition.id if definition is not None else None


def _frame_targets(node: SourceNode) -> list[SourceNode]:
    """The button nodes of a push button's node: itself, or a Row/Column group's cells."""
    kind = _node_type(node)
    if kind in _BUTTON_TYPES:
        return [node]
    if kind == "group":
        return [child for child in node.children if _node_type(child) in _BUTTON_TYPES]
    return []


def _button_colour(node: SourceNode) -> str | None:
    """The button colour the node paints (Qt's default Button when it states none); ``None`` when it
    paints none (a transparent colour, or one the frame cannot shade)."""
    key = qt_key(node, "backgroundColor")
    colour = node.qt_props.get(key) if key is not None else None
    if colour is None:
        colour = QT_DEFAULT_PALETTE["Button"]
    if not isinstance(colour, str) or not _HEX_COLOUR_RE.match(colour):
        return None
    if colour[7:9].lower() == "00":
        return None
    return colour.lower()


def _sheet_frame(node: SourceNode, border: dict[str, Any]) -> None:
    """A push button whose ``.ui`` stylesheet sets its border keeps it: drawn when the style is not
    none and the width is above 0 (Qt's defaults: no style, width 0), in its colour or the text colour."""
    style = border.get("borderStyle")
    width = border.get("borderWidth", 0)
    if style in (None, "none", "hidden") or not isinstance(width, (int, float)) or width <= 0:
        node.node_props["outlineWidth"] = 0
        return
    colour = border.get("borderColor")
    if colour is None:
        key = qt_key(node, "foregroundColor")
        colour = node.qt_props.get(key) if key is not None else None
    node.node_props["outlineColor"] = colour if isinstance(colour, str) else QT_DEFAULT_PALETTE["ButtonText"]
    node.node_props["outlineWidth"] = int(width) if float(width).is_integer() else width


def button_frames(ctx: Context) -> None:
    """Give every push button the frame Qt draws around it, as the IR's resting outline.

    Qt draws a push button with a frame (Fusion: an edge darker than the button colour; caQtDM's own
    buttons a raised border in ``background.darker(150)``), so a button reads as one on a canvas of its
    own colour. The node gets a :data:`BUTTON_FRAME_WIDTH` px ``outlineColor`` in the
    :data:`BUTTON_FRAME_SHADE` of its button colour, so a coloured button keeps a fitting edge. A
    ``flat`` button (and Hidden stacking, an invisible button) and a transparent button draw none. A button whose
    ``.ui`` stylesheet sets its own border keeps that border instead (:func:`_sheet_frame`; the cascade collected it
    in ``ctx.sheet_borders``). A caMessageButton outside ``Default`` draws its own raised border:
    :data:`MESSAGE_FRAME_WIDTH` px ``outset`` in the :data:`OUTSET_FRAME_SHADE` of its button colour.
    caRelatedDisplay, caShellCommand and a coloured caScriptButton do the same at the width of their own sheet
    (:func:`~pydmconverter.caqtdm.widgets.navigation.sheet_border`: 2 or 3 px, none on a Hidden button).
    """
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or widget.cls not in PUSH_BUTTON_CLASSES:
            continue
        if widget.props.get("flat") is True:
            continue
        for target in _frame_targets(node):
            if target.qt_props.get("flat") is True:
                continue
            border = ctx.sheet_borders.get(id(target))
            if border is not None:
                _sheet_frame(target, border)
                continue
            colour = _button_colour(target)
            if colour is None:
                continue
            if widget.cls == "caMessageButton" and not _takes_sheet_border(widget):
                width: int | None = MESSAGE_FRAME_WIDTH
            else:
                width = sheet_border(widget)
            if width == 0:
                continue
            if width is not None:
                target.node_props["outlineColor"] = qt_shade(colour, OUTSET_FRAME_SHADE)
                target.node_props["outlineWidth"] = width
                target.node_props["outlineStyle"] = "outset"
                continue
            target.node_props["outlineColor"] = qt_shade(colour, BUTTON_FRAME_SHADE)
            target.node_props["outlineWidth"] = BUTTON_FRAME_WIDTH


# --------------------------------------------------------------------------
# .ui QFrame frames on widgets whose node has no frame of its own
# --------------------------------------------------------------------------
# QTextEdit / QTextBrowser (a QAbstractScrollArea, StyledPanel Sunken by default), caNumeric (canumeric.h:33,
# an ENumeric QFrame) and the plots (cacartesianplot.h:63, a QwtPlot QFrame) draw the frame the .ui gives them
# (``frameShape`` / ``frameShadow`` / ``lineWidth``), as QFrame::drawFrame asks the style for
# CE_ShapedFrame (qframe.cpp:488-492, Qt 6.5). QCommonStyle draws it (qcommonstyle.cpp:2372-2441):
#
# - StyledPanel is the style's PE_Frame (:2396-2404). caQtDM runs with the platform style, Fusion here (see
#   QT_DEFAULT_PALETTE), whose PE_Frame is one 1 px rectangle in ``outline.lighter(108)``, ``outline`` the window
#   colour ``darker(140)`` (qfusionstyle.cpp:601-614, qfusionstyle_p_p.h:77-81), whatever the shadow and
#   lineWidth: #b8b8b8 on the default palette.
# - Box, Panel and WinPanel Plain are qDrawPlainRect in the foreground (WindowText) at lineWidth (:2390-2391,
#   :2406-2407, :2413-2414); a WinPanel is 2 px whatever its lineWidth (qframe.cpp:205-216 passes it no width).
# - A Sunken one is lit below and right and shaded above and left (qDrawShadeRect, qDrawShadePanel,
#   qDrawWinPanel); a Raised one the other way round.
#
# The IR's resting outline is one solid line, or two-toned (``outlineStyle: outset``), which the viewer draws
# with the top and left edges in the colour ``darker(200)`` and the bottom and right ``lighter(150)``
# (canopy-screen-runtime hover.tsx ``restingOutline``): the sunken look. So Sunken is two-toned in the window
# colour (#777777 above, #ffffff below, Qt's palette dark and light being #9f9f9f and #ffffff), and Raised, which
# no outline draws lit above, is one solid line in the palette's dark shade, the frame's outer edge.
FRAME_LINE_SHAPES = frozenset({"HLine", "VLine"})
FRAME_DARK_SHADE = ("darker", 150)
STYLED_PANEL_SHADES = (("darker", 140), ("lighter", 108))
WIN_PANEL_WIDTH = 2


def frame_outline(widget: CaWidget, node: SourceNode, shape: str, shadow: str) -> bool:
    """State the ``.ui`` frame of ``widget`` (``shape``, ``shadow`` already defaulted by the caller) as the node's
    resting outline; ``False`` when it is no box frame (NoFrame, or a line shape) and nothing was stated."""
    if shape == "NoFrame" or shape in FRAME_LINE_SHAPES:
        return False
    if shape == "StyledPanel":
        node.node_props["outlineColor"] = qt_shade(QT_DEFAULT_PALETTE["Window"], *STYLED_PANEL_SHADES)
        node.node_props["outlineWidth"] = 1
        return True
    width = widget.props.get("lineWidth")
    width = width if isinstance(width, int) and not isinstance(width, bool) else 1
    if shape == "WinPanel":
        width = WIN_PANEL_WIDTH
    if width <= 0:
        node.node_props["outlineWidth"] = 0
        return True
    if shadow == "Sunken":
        node.node_props["outlineColor"] = QT_DEFAULT_PALETTE["Window"]
        node.node_props["outlineStyle"] = "outset"
    elif shadow == "Raised":
        node.node_props["outlineColor"] = qt_shade(QT_DEFAULT_PALETTE["Window"], FRAME_DARK_SHADE)
    else:
        node.node_props["outlineColor"] = QT_DEFAULT_PALETTE["WindowText"]
    node.node_props["outlineWidth"] = width
    return True
