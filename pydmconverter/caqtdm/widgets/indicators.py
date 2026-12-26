"""Lowerers for caQtDM indicators: caLed, caByte, caByteController, caThermo, caLinearGauge,
caCircularGauge and caMeter.

The rules come from the caQtDM source, cited per class (commit bf3df34):

* ``caLed`` (caled.h:37-54; lib:7027-7090; caled.cpp:77-86) shows ``trueColor`` when the
  channel equals ``trueValue``, ``falseColor`` when it equals ``falseValue`` and
  ``undefinedColor`` otherwise. Defaults: ``trueValue`` "1", ``falseValue`` "0", true red,
  false gray, undefined black (caled.cpp:30-38). Numeric values become the two states of a
  ``pv-multi-state-led`` with the undefined colour as its fallback and an empty fallback
  label, as caQtDM draws no text in the undefined state. A value that is not a number cannot
  be a state, so the LED gets a colour rule on the channel instead. ``rectangular`` is the
  ``square`` LED, ``borderColor`` its outline. The node's box is the rectangle ELed paints
  (``ledWidth`` x ``ledHeight``, default 18, centred; square with the default gradient), and
  ``gradientEnabled`` (default true, eled.cpp:41) is its ``gradient``.
* ``caByte`` (cabyte.h:41-61) shows the bits ``startBit``..``endBit`` of its channel:
  a ``pv-byte-led`` with ``numBits`` = endBit - startBit + 1 and ``shift`` = the start bit, each in a
  1 px black outline (``cellStyle`` outlined, rectangle.cpp:37-38, 86-91). Its setters, applied in
  ``.ui`` order, clamp the range (cabyte.cpp:169-196): fewer than one bit is bit 0 alone, more than 32
  bits 0 to 31, so a start bit above the end bit shows bit 0.
  ``direction`` Up/Down is vertical, Left/Right horizontal; without one it is Down, so
  vertical (cabyte.cpp:54, cabytecontroller.cpp:51). Up and Left put the end bit in the first
  cell (cabyte.cpp:103-124): the byte LED's ``bigEndian`` (highest bit first). The on and off colours
  are ``foreground`` and
  ``background`` (cabyte.h:50-51, cabytecontroller.h:52-53; defaults blue and gray).
* ``caByteController`` (cabytecontroller.cpp:40-160) is a gap-less grid of push buttons, one
  per bit, labelled with the bit number in ``textColor`` (default black) on the on / off colour;
  a click toggles that bit and writes the word (Callback_ByteControllerClicked, lib:8021-8040). A start
  bit above the end bit warns.
  It becomes a ``group`` of one ``pv-button`` toggle per bit (``bit`` set: the button writes
  only that bit and colours itself by it), tiled as caQtDM's grid, and is recorded in
  ``ctx.writers``. Up / Left cells write ``endBit - startBit - i`` as caQtDM's signal mapping
  does (cabytecontroller.cpp:106-107). The cell writing bit 31 states ``signedWord``; a cell
  whose written bit lies outside 0..31 is not drawn, warned once per controller. ``colorMode`` Alarm colours the set
  bits by the channel's severity (setAlarmColors, cabytecontroller.cpp:204-231): a severity rule on each cell's on
  colour, INVALID white (cabytecontroller.cpp:218-221); the colours step is told not to look again.
* ``caThermo`` (cathermo.h:46-99) and ``caLinearGauge`` (cagauge.h:65-72) are filled bars:
  a ``pv-tank``, the bar type that carries channel or user limits, orientation, colours and
  scale. caThermo ``direction`` Down / Left fill from the top / right (``fillReversed``), as
  caQtDM swaps the limits (caqtdm_lib.cpp:2544-2549); its ``type`` Marker / PipeFromCenter is the
  tank's ``fillMode`` marker / center (qwt_thermo_marker_61.cpp:1062-1110), and caLinearGauge
  ``fillMode`` ALL / FROM_MIN / FROM_ZERO / FROM_REF (default ALL, cagauge.cpp:51) is whole /
  minimum / zero / reference. caLinearGauge draws a 1 px black outline round its bar in every
  ``colorMode`` (``barOutlineColor``, cagauge.cpp:171-198).
  caThermo colours follow cathermo.cpp:86-160: a black bar in a background.darker(125) pipe by
  default; colorMode Default a darkRed bar in a lightGray.darker(125) pipe; the alarm modes are the
  tank's ``alarmSensitive``, except with user limits, where the colours step keeps caQtDM's
  outside-the-limits rule. caThermo ``scalePosition`` NoScale hides the scale
  (qwt_thermo_marker.h:142-150; cathermo.cpp:265) unless its ``look`` draws one
  (cathermo.cpp:209-227). A horizontal pipe draws every other position but TopScale below it, a
  vertical one every position but RightScale left of it (qwt_thermo_marker.cpp:390-450): below /
  right is the tank's far side (``oppositeScaleVisible``). caThermo ``formatType`` / ``precision``
  / ``precisionMode`` (cathermo.cpp:525-553) are the scale labels' ``format`` / ``precision``.
  caThermo ``scaleValueEnabled``, when stated, is ``showValue`` (the value on the liquid, cathermo.cpp:488-500;
  default false, cathermo.cpp:111). ``decayOption`` draws a decaying peak line only on a vertical Pipe
  (qwt_thermo_marker_61.cpp:260, 655, 698): there it is ``peakDecayTime`` from ``decayTime`` (1.0 when silent,
  :172); on a horizontal, Marker or PipeFromCenter caThermo caQtDM draws nothing and nothing is emitted. A
  ``decayTime`` of 0 or less, which caQtDM divides by (:659), is not emitted and warns.
* The gauges (egauge.h:58-100) colour by their alarm limits in every ``colorMode`` (egauge.cpp:236-330):
  COLORBAR / GRADIENT / SINGLECOLOR are the ``zones`` bands / blend / value, in caQtDM's green,
  orange and red; ``alarmLimits`` Channel_Alarms / User_Alarms / None are ``zoneLimitsFrom``
  channel / stated (``lowError``, ``lowWarning``, ``highWarning``, ``highError``) / none
  (caqtdm_lib.cpp:5366-5393). Their ``valueFormat`` (default "%.1f", egauge.cpp:72) is the
  ``gaugeFormat``, as written, ``eng`` and text without a conversion included (eng_notation.cpp); one with
  more than one conversion, or one that is not a double's (``%d``, ``%s``), has no defined output in caQtDM
  and warns. ``numMajorTicks`` / ``numMinorTicks`` (defaults 6 linear, 11 circular, and 5: egauge.h:41-43)
  are ``scaleDivisions`` = majors - 1 and ``scaleMinorDivisions`` = minors, each at least 1 (egauge.cpp:218-228
  does not clamp; cagauge.cpp:261-290). ``referenceEnabled`` (default true) and ``reference`` (default 3,
  egauge.cpp:45-58) are ``showReferenceMarker`` and ``reference``. A fixed black pen draws their scale,
  labels and value (``foregroundColor``), and caCircularGauge fills its inner circle with the window colour
  (``faceColor``).
* ``caCircularGauge`` (egauge.h:58-100; cagauge.h:116-117) and ``caMeter``
  (cameter.h:50-84) are dials: a ``pv-meter`` with user limits when the limits are user-set, a
  300 / 270 degree sweep, and the scale shown unless ``scaleEnabled`` is false. caMeter fills the whole
  dial circle (``faceFill`` circle, cameter.cpp:312-326), caCircularGauge its inner circle in the window colour
  (``circle``, cagauge.cpp:542). caCircularGauge ``externalScale`` is ``scalePlacement`` outside / inside, inside
  when silent (cagauge.cpp:430, 446-455, 592-596, 645-648); caLinearGauge's ``externalScale`` has no effect in
  caQtDM (only
  caCircularGauge reads it) and is not emitted. A caMeter's
  ``formatType`` / ``precision`` / ``precisionMode`` (cameter.cpp:209-234) are its value's
  ``format`` / ``precision``, with printf exponents. Its needle is red on a light grey knob in every
  mode (its own palette, cameter.cpp:132); its other colours, Static and alarm, are the colours
  step's (:mod:`pydmconverter.caqtdm.colors`).
* Scale labels: caMeter, caCircularGauge and caThermo size their label font from the widget's box
  whatever the ``.ui`` font is; that size is the ``fontSize`` (see :func:`_dial_scale_font` and
  :func:`_thermo_scale_font`), raised to the readable floor. caLinearGauge draws them in the ``.ui``
  font, also raised to that floor.
* Channel limits: a tank takes the channel's display limits when they differ, else its stated range,
  which is the range caQtDM keeps when they are equal: caThermo's ``.ui`` ``minValue`` / ``maxValue``
  (Qwt's 0..100 when silent), caLinearGauge's 0..1000 (caqtdm_lib.cpp:5335-5342).

Channels, visibility and the colour modes of the classes the colours step handles are left on
the widget for the later steps; every other property not carried is listed as dropped.
"""

from __future__ import annotations

import colorsys
import json
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.local_pv import is_gateway_channel
from pydmconverter.caqtdm.colors import (
    ALARM_COLOURS,
    NO_CHANNEL_WARNING,
    NO_SEVERITY_WARNING,
    QT_DEFAULT_PALETTE,
    is_soft_channel,
)
from pydmconverter.caqtdm.fonts import FLOOR_FONT_PX, fitted_font_px, text_em
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.caqtdm.widgets.misc_displays import bit_range
from pydmconverter.ir.source import RuleSpec, SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

__all__ = [
    "BIT_ORDER_WARNING",
    "BIT_RANGE_WARNING",
    "LED_RULE_WARNING",
    "LOWERERS",
    "UNCARRIED_WARNING",
    "UNDEFINED_FORMAT_EFFECT",
]

# The cell whose written bit is 31 writes the word as a signed 32-bit value (caqtdm_lib.cpp:8029-8040).
_SIGN_BIT = 31
# caQtDM's word is 32 bits (caqtdm_lib.cpp:8029-8040); a cell mapped outside 0..31 is not drawn.
BIT_RANGE_WARNING = (
    "{widget}: the cells {cells} write bits {bits}, outside the 32-bit word caQtDM writes; no cell is drawn for them"
)
# caByteController only: caByte's setters clamp a reversed range (cabyte.cpp:169-196).
BIT_ORDER_WARNING = "{widget}: startBit {start} above endBit {end}; the reversed bit order is not carried"
UNCARRIED_WARNING = "{widget}: {prop} {value} is not carried; {effect}"
LED_RULE_WARNING = (
    "{widget}: trueValue/falseValue {values} are not all numbers; the colour follows a rule on the channel"
)

# Read by the later steps (visibility, colours, soft channels), so never listed as dropped here.
_LATER_STEPS = frozenset({"channel", "channelB", "channelC", "channelD", "visibility", "visibilityCalc"})
# Classes whose colorMode the colours step reads.
_COLOUR_STEP_CLASSES = frozenset({"caLed", "caByte", "caByteController", "caThermo", "caMeter"})

# caled.cpp:30-38 defaults (Qt::gray is #a0a0a4).
_LED_DEFAULTS = {
    "trueValue": "1",
    "falseValue": "0",
    "trueColor": "#ff0000",
    "falseColor": "#a0a0a4",
    "undefinedColor": "#000000",
}
# ELed's default LED size, px (eled.cpp:38).
_LED_SIZE = 18
_BYTE_DEFAULT_START = 0
# cabyte.cpp:42, cabytecontroller.cpp:48: endBit defaults to 31; at most 32 bits (cabyte.cpp:169-196).
_BYTE_DEFAULT_END = 31
_BYTE_MAX_BITS = 32
# cabytecontroller.cpp:52-54: true blue, false gray (Qt::gray #a0a0a4), text black.
_CONTROLLER_DEFAULTS = {"foreground": "#0000ff", "background": "#a0a0a4", "textColor": "#000000"}
# cabyte.cpp:54-55: caByte's true Qt::blue and false Qt::gray.
_BYTE_DEFAULTS = {"foreground": "#0000ff", "background": "#a0a0a4"}
# cabyte.cpp:54 / cabytecontroller.cpp:51: Down; Up and Left draw the end bit first (cabyte.cpp:105).
_BYTE_DEFAULT_DIRECTION = "Down"
_END_BIT_FIRST = frozenset({"Up", "Left"})
_VERTICAL = frozenset({"Up", "Down"})
_HORIZONTAL = frozenset({"Left", "Right"})
# caQtDM's INVALID_ALARM colour for the bit / LED widgets (alarmdefs.h:35 AL_WHITE;
# cabyte.cpp:152-154, cabytecontroller.cpp:218-221).
_INVALID_SEVERITY = 3
_INVALID_COLOUR = "#ffffff"
# caThermo Down / Left fill from the top / right (caqtdm_lib.cpp:2544-2549).
_REVERSED_FILL = frozenset({"Down", "Left"})
_USER_LIMITS = frozenset({"User", "User_Limits"})
# cathermo.cpp:86-94: Static colours, and the Default mode's bar (Qt::darkRed) and pipe (Qt::lightGray).
_THERMO_DEFAULTS = {"foreground": "#000000", "background": "#e0e0e0", "textColor": "#000000"}
_THERMO_DEFAULT_MODE_FILL = "#800000"
_THERMO_DEFAULT_MODE_PIPE = "#c0c0c0"
# caMeter's needle palette, fixed in its constructor and untouched by colorTheme (cameter.cpp:132):
# QwtDialSimpleNeedle(Arrow, true, Qt::red, QColor(Qt::gray).lighter(130)); Qwt fills the arrow with
# the Mid colour and the knob with the Base colour (qwt_dial_needle.cpp, drawNeedle).
_METER_NEEDLE = {"needleColor": "#ff0000", "knobColor": "#d0d0d5"}


def _number(value: Any) -> int | float | None:
    """The numeric value of a caQtDM number or numeric text, else ``None``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return None


def _dropped(widget: CaWidget, used: set[str]) -> list[str]:
    """caQtDM properties neither carried nor left for a later step, in source order."""
    later = _LATER_STEPS | ({"colorMode"} if widget.cls in _COLOUR_STEP_CLASSES else set())
    return [key for key in widget.props if key not in used and key not in later]


def _channel(widget: CaWidget, ctx: Context, qt_props: dict[str, Any], warnings: list[str]) -> str | None:
    text = widget.props.get("channel")
    if not isinstance(text, str) or not text.strip():
        return None
    address = ctx.channel(text, warnings)
    qt_props["channel"] = address
    return address


def _color(widget: CaWidget, key: str, target: str, qt_props: dict[str, Any], used: set[str]) -> None:
    value = widget.props.get(key)
    if isinstance(value, str):
        qt_props[target] = value
        used.add(key)


def _node(
    widget: CaWidget,
    qt_class: str | None,
    registry_id: str,
    qt_props: dict[str, Any],
    warnings: list[str],
    used: set[str],
    rules: list[RuleSpec] | None = None,
) -> SourceNode:
    return SourceNode(
        qt_class=qt_class,
        qt_props=qt_props,
        registry_id=registry_id,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used),
        rules=rules or [],
    )


# --------------------------------------------------------------------------
# caLed
# --------------------------------------------------------------------------
#: ELed's border colour (eled.cpp:52 setBorderColor(Qt::black)).
LED_DEFAULT_BORDER = "#000000"


def _lower_led(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    used = set(_LED_DEFAULTS)
    address = _channel(widget, ctx, qt_props, warnings)
    # caQtDM draws the undefined colour with no text (caled.cpp:77-86): never a fallback label.
    qt_props["fallbackLabel"] = ""
    if isinstance(props.get("rectangular"), bool):
        qt_props["square"] = props["rectangular"]
        used.add("rectangular")
    # ELed's border is black unless set (eled.cpp:52): its pen in every mode and the gradients' last stop
    # (eled.cpp:104-136).
    qt_props["lineColor"] = LED_DEFAULT_BORDER
    _color(widget, "borderColor", "lineColor", qt_props, used)
    geometry = _led_box(widget, used)
    # ELed shades the LED from white to its colour while gradientEnabled (default true, eled.cpp:41, 104-110).
    qt_props["caGradient"] = props.get("gradientEnabled", True) is not False
    # linearGradient (default false, eled.cpp:42) shades along the diagonal instead of from the centre
    # (eled.cpp:104-131).
    if props.get("linearGradient") is True:
        qt_props["caGradientStyle"] = "linear"
    if "linearGradient" in props:
        used.add("linearGradient")
    spec = {key: props.get(key, default) for key, default in _LED_DEFAULTS.items()}
    for key in ("trueColor", "falseColor", "undefinedColor"):
        if not isinstance(spec[key], str):
            spec[key] = _LED_DEFAULTS[key]
    true_value, false_value = _number(spec["trueValue"]), _number(spec["falseValue"])
    rules: list[RuleSpec] = []
    if true_value is not None and false_value is not None:
        qt_props["states"] = [
            {"value": true_value, "label": "", "color": spec["trueColor"]},
            {"value": false_value, "label": "", "color": spec["falseColor"]},
        ]
        qt_props["fallbackColor"] = spec["undefinedColor"]
    else:
        values = [str(spec["trueValue"]), str(spec["falseValue"])]
        warnings.append(LED_RULE_WARNING.format(widget=widget.label, values=values))
        qt_props["states"] = []
        qt_props["fallbackColor"] = spec["undefinedColor"]
        if address is not None:
            rules.append(
                RuleSpec(
                    target_property="fallbackColor",
                    name="caLed value",
                    pvs=[(address, True)],
                    conditions=[
                        (_equals(spec["trueValue"]), spec["trueColor"]),
                        (_equals(spec["falseValue"]), spec["falseColor"]),
                    ],
                    default=spec["undefinedColor"],
                )
            )
    node = _node(widget, None, "pv-multi-state-led", qt_props, warnings, used, rules)
    node.geometry = geometry
    return node


def _led_box(widget: CaWidget, used: set[str]) -> tuple[int, int, int, int]:
    """The rectangle ELed paints (eled.cpp:73-101): ``ledWidth`` x ``ledHeight`` (default 18,
    eled.cpp:38, at most the widget, eled.cpp:189-210) centred in the widget, or the widget less
    1 px a side with ``scaleContents``; square (the smaller side) while ``gradientEnabled``
    (default true, eled.cpp:41). The target LED fills its box, so the box is that rectangle."""
    props = widget.props
    x, y, width, height = widget.geometry or (0, 0, 0, 0)
    used.update(key for key in ("ledWidth", "ledHeight", "scaleContents", "gradientEnabled") if key in props)
    gradient = props.get("gradientEnabled", True) is not False
    if props.get("scaleContents") is True:
        led_w, led_h = width - 2, height - 2
    else:
        led_w = min(_bit(props.get("ledWidth"), _LED_SIZE), width)
        led_h = min(_bit(props.get("ledHeight"), _LED_SIZE), height)
    if gradient:
        led_w = led_h = min(led_w, led_h)
    led_w, led_h = max(1, led_w), max(1, led_h)
    return (x + round((width - led_w) / 2), y + round((height - led_h) / 2), led_w, led_h)


def _equals(value: Any) -> str:
    number = _number(value)
    return f"{{0}} == {number}" if number is not None else f"{{0}} == {json.dumps(str(value))}"


# --------------------------------------------------------------------------
# caByte / caByteController
# --------------------------------------------------------------------------
def _bit(value: Any, default: int) -> int:
    number = _number(value)
    return int(number) if number is not None and number >= 0 else default


def _lower_byte(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    used = {"startBit", "endBit"}
    _channel(widget, ctx, qt_props, warnings)
    if widget.cls == "caByte":
        # cabyte.cpp:169-196: each setter, in .ui order, clamps the range; a reversed one becomes bit 0.
        start, end = bit_range(props, end=_BYTE_DEFAULT_END, max_bits=_BYTE_MAX_BITS)
        qt_props["numBits"] = end - start + 1
        qt_props["shift"] = start
        # rectangle.cpp:37-38, 86-91: each cell in a 1 px black outline.
        qt_props["caCellStyle"] = "outlined"
    else:
        start = _bit(props.get("startBit"), _BYTE_DEFAULT_START)
        end = _bit(props.get("endBit"), _BYTE_DEFAULT_END)
        if start > end:
            warnings.append(BIT_ORDER_WARNING.format(widget=widget.label, start=start, end=end))
    direction = props.get("direction", _BYTE_DEFAULT_DIRECTION)
    if direction not in _VERTICAL and direction not in _HORIZONTAL:
        direction = _BYTE_DEFAULT_DIRECTION
    qt_props["orientation"] = "Vertical" if direction in _VERTICAL else "Horizontal"
    used.add("direction")
    if direction in _END_BIT_FIRST and widget.cls == "caByte":
        # cabyte.cpp:103-124: bit startBit+i goes to cell endBit-startBit-i, the highest bit first.
        qt_props["bigEndian"] = True
    _color(widget, "foreground", "onColor", qt_props, used)
    _color(widget, "background", "offColor", qt_props, used)
    if widget.cls == "caByte":
        # cabyte.cpp:54-55: true Qt::blue, false Qt::gray, when the file sets no colour.
        qt_props.setdefault("onColor", _BYTE_DEFAULTS["foreground"])
        qt_props.setdefault("offColor", _BYTE_DEFAULTS["background"])
    if widget.cls == "caByteController":
        return _byte_controller(widget, ctx, qt_props.get("channel"), (start, end), direction, warnings, used)
    return _node(widget, "PyDMByteIndicator", "pv-byte-led", qt_props, warnings, used)


def _byte_controller(
    widget: CaWidget,
    ctx: Context,
    address: str | None,
    bits: tuple[int, int],
    direction: str,
    warnings: list[str],
    used: set[str],
) -> SourceNode:
    """caByteController -> a ``group`` of ``pv-button`` bit toggles tiled like its QGridLayout."""
    props = widget.props
    start, end = bits
    ctx.writers[id(widget)] = address
    colours = {
        key: props[key] if isinstance(props.get(key), str) else default for key, default in _CONTROLLER_DEFAULTS.items()
    }
    used.update(("foreground", "background", "textColor"))
    low, high = min(start, end), max(start, end)
    count = high - low + 1
    _, _, width, height = widget.geometry or (0, 0, 0, 0)
    vertical = direction in _VERTICAL
    span = height if vertical else width
    rules, colours["foreground"] = _controller_alarm(widget, address, colours["foreground"], warnings, used)
    cells: list[SourceNode] = []
    outside: list[tuple[int, int]] = []
    for i in range(count):
        # cabytecontroller.cpp:103-108: Down/Right cell i is bit start+i; Up/Left cell i shows
        # end-i and writes end-start-i.
        shown, written = (low + i, low + i) if direction not in _END_BIT_FIRST else (high - i, high - low - i)
        if not 0 <= written <= _SIGN_BIT:
            outside.append((shown, written))  # No cell outside the 32-bit word
            continue
        a, b = round(i * span / count), round((i + 1) * span / count)
        geometry = (0, a, width, b - a) if vertical else (a, 0, b - a, height)
        label = str(shown)
        cell_props: dict[str, Any] = {
            "bit": written,
            "buttonType": "toggle",
            "text": label,
            "onColor": colours["foreground"],
            "offColor": colours["background"],
            "foregroundColor": colours["textColor"],
        }
        if address is not None:
            cell_props["channel"] = address
            cell_props["readbackChannel"] = address
        px = fitted_font_px("WidthAndHeight", geometry[2], geometry[3], label)
        if px is not None:
            cell_props["fontSize"] = px
        cell_node_props: dict[str, Any] = {}
        if written == _SIGN_BIT:
            # caQtDM sets bit 31 with ``number |= 1 << bit`` on an int and writes the sign-extended
            # negative value (caqtdm_lib.cpp:8034-8037).
            cell_props["caSignedWord"] = True
        cells.append(
            SourceNode(
                qt_class="PyDMPushButton",
                qt_props=cell_props,
                registry_id="pv-button",
                geometry=geometry,
                raw_class=widget.cls,
                rules=[_copy_rule(rule) for rule in rules],
                node_props=cell_node_props,
            )
        )
    if outside:
        outside.sort(key=lambda cell: cell[1])
        warnings.append(
            BIT_RANGE_WARNING.format(
                widget=widget.label,
                cells=", ".join(str(shown) for shown, _ in outside),
                bits=", ".join(str(written) for _, written in outside),
            )
        )
    node = SourceNode(
        qt_class=None,
        qt_props={"layoutMode": "absolute"},
        registry_id="group",
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used | {"colorMode"}),
        children=cells,
    )
    return node


def _copy_rule(rule: RuleSpec) -> RuleSpec:
    return RuleSpec(rule.target_property, rule.name, list(rule.pvs), list(rule.conditions), rule.default)


def _controller_alarm(
    widget: CaWidget, address: str | None, true_colour: str, warnings: list[str], used: set[str]
) -> tuple[list[RuleSpec], str]:
    """``colorMode`` Alarm: set bits take the severity colour (cabytecontroller.cpp:204-231).

    Done here because the cells, not the group, carry the on colour; ``colorMode`` is taken off
    the widget so the colours step (which recolours the node it finds) leaves the group alone.
    Returns the cells' rules and their static on colour.
    """
    mode = str(widget.props.pop("colorMode", "Static")).split("::")[-1]
    used.add("colorMode")
    if mode != "Alarm":
        return [], true_colour
    if address is None:
        warnings.append(NO_CHANNEL_WARNING.format(widget=widget.label, mode=mode))
        return [], true_colour
    if is_soft_channel(address):
        # A soft or internal channel never carries a severity, so caQtDM shows it NO_ALARM
        # (mutexKnobData.cpp:323-343, internal_channel.cpp:554-560) and setAlarmColors paints
        # the set bits green (cabytecontroller.cpp:204-232): the on colour is fixed.
        return [], ALARM_COLOURS[0]
    if not is_gateway_channel(address):
        warnings.append(NO_SEVERITY_WARNING.format(widget=widget.label, mode=mode, channel=address))
        return [], true_colour
    colours = {**ALARM_COLOURS, _INVALID_SEVERITY: _INVALID_COLOUR}
    conditions = [(f"severity({{0}})=={level}", colour) for level, colour in colours.items()]
    return [RuleSpec("onColor", "alarm color", [(address, True)], conditions, true_colour)], true_colour


# --------------------------------------------------------------------------
# Limits shared by the bars and dials
# --------------------------------------------------------------------------
def _user_limits(widget: CaWidget, used: set[str]) -> bool:
    """True when the widget's display limits are user-set (``limitsMode`` / ``displayLimits``)."""
    for key in ("limitsMode", "displayLimits"):
        if key in widget.props:
            used.add(key)
            return widget.props[key] in _USER_LIMITS
    return False


def _stated_limits(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    """The ``.ui`` ``minValue`` / ``maxValue`` that are numbers, as ``userMinimum`` / ``userMaximum``."""
    for key, target in (("minValue", "userMinimum"), ("maxValue", "userMaximum")):
        number = _number(widget.props.get(key)) if key in widget.props else None
        if number is not None:
            qt_props[target] = number
            used.add(key)


def _limits(widget: CaWidget, qt_props: dict[str, Any], used: set[str], *, from_pv_key: bool) -> None:
    if _user_limits(widget, used):
        _stated_limits(widget, qt_props, used)
        if from_pv_key:
            qt_props["limitsFromPV"] = False
    elif from_pv_key:
        # The tank takes the channel's display limits when they differ, else its minValue..maxValue: the range
        # caQtDM keeps when they are equal. caThermo keeps its .ui minValue / maxValue (lib:5741-5755 sets the
        # channel's only when they differ); caLinearGauge takes 0..1000 (UpdateGauge, lib:5335-5342), whatever
        # its .ui says.
        qt_props["limitsFromPV"] = True
        if widget.cls == "caLinearGauge":
            qt_props["userMinimum"], qt_props["userMaximum"] = _GAUGE_CHANNEL_FALLBACK
        else:
            _stated_limits(widget, qt_props, used)
    else:
        # A dial on channel limits takes them when they differ, else 0..1000 (UpdateGauge, lib:5335-5342;
        # UpdateMeter, lib:5406-5411), whatever its .ui says: the meter's limitsFromPV with that range.
        qt_props["caLimitsFromPV"] = True
        qt_props["userMinimum"], qt_props["userMaximum"] = _GAUGE_CHANNEL_FALLBACK


def _font(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    if widget.props.get("fontSize") is not None:
        qt_props["fontSize"] = widget.props["fontSize"]


# --------------------------------------------------------------------------
# Scale label size: caMeter, caCircularGauge and caThermo set their own label font from the widget's
# size, whatever the .ui font says. It is stated as the tank's or meter's ``fontSize`` in pixels at
# 96 DPI, raised to the readable floor (fonts.FLOOR_FONT_PX) where caQtDM's own size is below it.
# --------------------------------------------------------------------------
# Cathermo.cpp:47-48: the label font stays within 3..20 pt.
_THERMO_FONT_PT = (3.0, 20.0)
# QwtAbstractScale's default range, which a caThermo shows until its channel or .ui says otherwise.
_THERMO_DEFAULT_RANGE = (0.0, 100.0)


def _px(points: float) -> int:
    return max(FLOOR_FONT_PX, round(points * 96 / 72))


def _dial_scale_font(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    """caMeter: ``width/25`` pt, at least 3 (resizeEvent, cameter.cpp:329-337). caCircularGauge: 5.4 pt
    (5.5 with an external scale) in its 100-unit window on the smaller side (cagauge.cpp:446-450, 649-655)."""
    if widget.geometry is None:
        return
    _, _, w, h = widget.geometry
    if widget.cls == "caMeter":
        points = max(3.0, w / 25)
    else:
        points = (5.5 if qt_props.get("caScalePlacement") == "outside" else 5.4) * min(w, h) / 100
    qt_props["fontSize"] = _px(points)


def _label_text(value: float, qt_props: dict[str, Any]) -> str:
    """A caThermo scale label as setScaleLabel prints it (cathermo.cpp:558-585), for its width."""
    if qt_props.get("caFormatTemplate") == "%d":
        return str(int(value))
    precision = qt_props.get("caPrecision", 1)  # cathermo.cpp:108: precision 1 until the channel says
    if qt_props.get("caFormat") == "exponential" or (
        qt_props.get("caFormat") == "compact" and value != 0 and not 1e-4 < abs(value) < 1e4
    ):
        return f"{value:.{precision}e}"
    return f"{value:.{precision}f}"


def _thermo_scale_font(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    """caThermo with a scale fits its longest label to the room beside the pipe: ``width*3/5 - 15`` when
    vertical, ``height*3/5 - 10`` when horizontal (cathermo.cpp:426-478; caQtDM measures the label's width
    against that room in both directions), within 3..20 pt. The labels are those of the .ui's limits,
    else Qwt's 0..100: with channel limits they are the range the scale keeps until the channel states one
    (a channel's limits are not known here, as a readout's value is not)."""
    if widget.geometry is None or (qt_props.get("scaleVisible") is False and not qt_props.get("oppositeScaleVisible")):
        return
    _, _, w, h = widget.geometry
    room = w * 3 / 5 - 15 if qt_props.get("orientation", "vertical") == "vertical" else h * 3 / 5 - 10
    low = _number(widget.props["minValue"]) if "minValue" in widget.props else None
    high = _number(widget.props["maxValue"]) if "maxValue" in widget.props else None
    ends = (_THERMO_DEFAULT_RANGE[0] if low is None else low, _THERMO_DEFAULT_RANGE[1] if high is None else high)
    em = max(text_em(_label_text(float(v), qt_props)) for v in ends)
    points = room * 72 / 96 / em if room > 0 and em > 0 else _THERMO_FONT_PT[0]
    qt_props["fontSize"] = _px(min(_THERMO_FONT_PT[1], max(_THERMO_FONT_PT[0], points)))


# --------------------------------------------------------------------------
# caThermo / caLinearGauge -> pv-tank
# --------------------------------------------------------------------------
# caThermo ``type`` (qwt_thermo_marker.h:128; fillRect, qwt_thermo_marker_61.cpp:1062-1110): Pipe fills
# from the minimum, Marker draws a band at the value, PipeFromCenter fills from the middle of the range.
_THERMO_FILL = {"Marker": "marker", "PipeFromCenter": "center"}
# caThermo ``look`` (cathermo.cpp:209-227): these looks draw a scale where scalePosition says none.
_THERMO_SCALE_LOOKS = frozenset({"Outline", "Limits", "ChannelV"})
# caLinearGauge ``fillMode`` (cagauge.h:65-71; default ALL, cagauge.cpp:51).
_GAUGE_FILL = {"ALL": "whole", "FROM_MIN": "minimum", "FROM_ZERO": "zero", "FROM_REF": "reference"}
# egauge.cpp:45-58: colorMode COLORBAR, referenceEnabled true, reference 3, the alarm limits -10/-5/5/10,
# valueFormat "%.1f".
_GAUGE_REFERENCE = 3
# The range of a caLinearGauge, caCircularGauge or caMeter on channel limits whose channel's display limits are
# equal (UpdateGauge, caqtdm_lib.cpp:5335-5342; UpdateMeter, 5406-5411).
_GAUGE_CHANNEL_FALLBACK = (0.0, 1000.0)
_GAUGE_VALUE_FORMAT = "%.1f"
# egauge.h:41-43: LINEAR_MAJOR_TICKS, CIRCULAR_MAJOR_TICKS and NUM_MINOR_TICKS, set by each constructor
# (cagauge.cpp:55-56, 431-432).
_GAUGE_MAJOR_TICKS = {"caLinearGauge": 6, "caCircularGauge": 11}
_GAUGE_MINOR_TICKS = 5
# The dial face. caMeter fills its whole dial circle (cameter.cpp:312-326); caCircularGauge fills its inner circle with the window
# colour over the colour bar (drawColorBar, cagauge.cpp:542), a full circle too.
_FACE_FILL = {"caMeter": "circle", "caCircularGauge": "circle"}
# EAbstractGauge colorMode (egauge.h:94-99; configure / setValue, egauge.cpp:236-330): COLORBAR the five
# zones as bands, GRADIENT the same as a gradient through the midpoints, SINGLECOLOR the value's zone.
_GAUGE_ZONES = {"COLORBAR": "bands", "GRADIENT": "blend", "SINGLECOLOR": "value"}
# alarmLimits (egauge.h:88; UpdateGauge, caqtdm_lib.cpp:5366-5393): the channel's alarm limits, the
# .ui's own, or None (every limit at the range ends: the whole range is normal).
_GAUGE_ZONE_LIMITS = {"Channel_Alarms": "channel", "User_Alarms": "stated", "None": "none"}
_GAUGE_LIMITS = (
    ("lowError", "lowAlarm", -10),
    ("lowWarning", "lowWarning", -5),
    ("highWarning", "highWarning", 5),
    ("highError", "highAlarm", 10),
)
# egauge.cpp:41, 49: normal Qt::green, warning ORANGE (243,186,7), error Qt::red.
_GAUGE_ZONE_COLOURS = {"caNormalZoneColor": "#00ff00", "caWarningZoneColor": "#f3ba07", "caAlarmZoneColor": "#ff0000"}
_GAUGE_PEN = "#000000"
# caMeter / caThermo formatType (cameter.cpp:209-234, cathermo.cpp:525-553): engr_notation prints
# "%.Nle" as exponential does; truncated prints the value cast to int with "%d".
_NUMBER_FORMAT = {
    "decimal": "decimal",
    "exponential": "exponential",
    "engr_notation": "exponential",
    "compact": "compact",
}
_MAX_PRECISION = 17
# Formats whose text has an exponent, which caQtDM writes as C printf does.
_EXPONENT_FORMATS = frozenset({"exponential", "engineering", "compact"})
# A printf conversion of a gauge's valueFormat (after "%%" is taken out): flags, width, precision, length and
# the conversion letter (none when the template ends in "%").
_CONVERSION_RE = re.compile(r"%[-+ 0#']*[0-9*]*(?:\.[0-9*]*)?(?:hh|h|ll|l|L|q|j|z|t)?([A-Za-z])?")
# EAbstractGauge passes the value as a double (egauge.cpp:284-300, cagauge.cpp:670-674).
_DOUBLE_CONVERSIONS = frozenset("eEfFgGaA")
# A sweep of the dial, degrees: caMeter setScaleArc(0, 270) (cameter.cpp:104), caCircularGauge
# m_arcLength 300 (cagauge.cpp:426).
_SWEEP = {"caMeter": 270, "caCircularGauge": 300}


def _lower_bar(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    used: set[str] = set()
    _channel(widget, ctx, qt_props, warnings)
    _limits(widget, qt_props, used, from_pv_key=True)
    if widget.cls == "caThermo":
        _thermo(widget, qt_props, warnings, used)
    else:
        orientation = props.get("orientation")
        if orientation in ("Horizontal", "Vertical"):
            qt_props["orientation"] = orientation.lower()
            used.add("orientation")
        fill = _enum(props.get("fillMode"), "ALL")
        if fill in _GAUGE_FILL:
            qt_props["caFillMode"] = _GAUGE_FILL[fill]
            used.add("fillMode")
        # Only caCircularGauge reads externalScale (cagauge.cpp:448, 592, 645): on the bar it has no effect.
        if "externalScale" in props:
            used.add("externalScale")
        # cagauge.cpp:171-198: a 1 px black outline round the bar in every colorMode (the painter's pen).
        qt_props["caBarOutlineColor"] = _GAUGE_PEN
        _gauge(widget, qt_props, warnings, used)
    for key, target in (("scaleEnabled", "scaleVisible"), ("logScale", "logScale")):
        if isinstance(props.get(key), bool):
            qt_props[target] = props[key]
            used.add(key)
    if "oppositeScaleVisible" in qt_props:
        # The scale sits on the far side only; scaleEnabled false hides it there too.
        qt_props["scaleVisible"] = False
        qt_props["oppositeScaleVisible"] = props.get("scaleEnabled") is not False
    _font(widget, qt_props)
    if widget.cls == "caThermo":
        _thermo_scale_font(widget, qt_props)
    elif isinstance(qt_props.get("fontSize"), (int, float)):
        # caLinearGauge draws its labels in the .ui font, shrunk to their room (cagauge.cpp:352-415); ND-64:
        # a scale label is never drawn below the readable floor.
        qt_props["fontSize"] = max(FLOOR_FONT_PX, qt_props["fontSize"])
    return _node(widget, None, "pv-tank", qt_props, warnings, used)


def _thermo(widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], used: set[str]) -> None:
    """caThermo's direction, colours, scale, fill type, alarm mode and scale-label format."""
    props = widget.props
    direction = props.get("direction")
    if direction in _VERTICAL or direction in _HORIZONTAL:
        qt_props["orientation"] = "vertical" if direction in _VERTICAL else "horizontal"
        used.add("direction")
        if direction in _REVERSED_FILL:
            # caqtdm_lib.cpp:2544-2549: Down / Left swap the limits, so the bar fills from the top / right.
            qt_props["caFillReversed"] = True
    _thermo_colours(widget, qt_props, used)
    _thermo_scale(widget, qt_props, used)
    kind = _enum(props.get("type"), "Pipe")
    if "type" in props:
        used.add("type")
    if kind in _THERMO_FILL:
        qt_props["caFillMode"] = _THERMO_FILL[kind]
    # cathermo.h:99: the alarm modes fill with the severity colour. With user limits caQtDM's alarm is
    # the value outside minValue..maxValue, not the severity: the colours step keeps that rule.
    mode = _enum(props.get("colorMode", props.get("colMode")), "Static")
    if mode.startswith("Alarm") and not _user_limits(widget, set()):
        qt_props["caAlarmSensitive"] = True
    # cathermo.cpp:108-110: precision 1 from the channel, decimal.
    _number_format(widget, qt_props, used, default_precision=1)
    _thermo_value_and_peak(widget, qt_props, warnings, used, vertical_pipe=kind == "Pipe")


_THERMO_DECAY_TIME = 1.0  # qwt_thermo_marker_61.cpp:172
_MACRO = re.compile(r"\$[({]")


def _thermo_value_and_peak(
    widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], used: set[str], *, vertical_pipe: bool
) -> None:
    """``scaleValueEnabled`` -> ``showValue`` when stated (an absent one draws caQtDM's default, false). With
    ``decayOption`` a vertical Pipe draws a peak line that decays at ``decayTime`` (qwt_thermo_marker_61.cpp:
    260, 655-670, 698); caQtDM draws it nowhere else, so nothing is emitted there. A time of 0 or less, which
    caQtDM divides by (:659) and the field does not take, warns."""
    props = widget.props
    if isinstance(props.get("scaleValueEnabled"), bool):
        qt_props["caShowValue"] = props["scaleValueEnabled"]
        used.add("scaleValueEnabled")
    used.update(key for key in ("decayOption", "decayTime") if key in props)
    vertical = qt_props.get("orientation", "vertical") == "vertical"
    if props.get("decayOption") is not True or not (vertical and vertical_pipe):
        return
    raw = props.get("decayTime", _THERMO_DECAY_TIME)
    number = _number(raw)
    if number is not None and number > 0:
        qt_props["caPeakDecayTime"] = number
    elif number is None and isinstance(raw, str) and _MACRO.search(raw):
        qt_props["caPeakDecayTime"] = raw.strip()
    else:
        warnings.append(_uncarried(widget, "decayTime", raw, DECAY_TIME_EFFECT))


def _thermo_scale(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    """caThermo ``scalePosition`` and ``look``. NoScale hides the scale (qwt_thermo_marker.h:142-150;
    cathermo.cpp:265) unless ``look`` is a scale look, which then draws it left of a vertical pipe and
    below a horizontal one (cathermo.cpp:209-227, 242-293: Designer sets scalePosition before look). A
    horizontal pipe draws every other position but TopScale below it, a vertical one every position but
    RightScale left of it (qwt_thermo_marker.cpp:390-450): below / right is the tank's far side
    (``oppositeScaleVisible``)."""
    props = widget.props
    horizontal = qt_props.get("orientation") == "horizontal"
    position = _enum(props.get("scalePosition"), "") or None
    if "scalePosition" in props:
        used.add("scalePosition")
    if "look" in props:
        used.add("look")
    if position == "NoScale" and _enum(props.get("look"), "noLabel") in _THERMO_SCALE_LOOKS:
        position = "BottomScale" if horizontal else "LeftScale"
    if position == "NoScale":
        qt_props["scaleVisible"] = False
    elif (position != "TopScale") if horizontal else (position == "RightScale"):
        qt_props["scaleVisible"] = False
        qt_props["oppositeScaleVisible"] = True


def _number_format(widget: CaWidget, qt_props: dict[str, Any], used: set[str], *, default_precision: int) -> None:
    """caMeter / caThermo ``formatType``, ``precision`` and ``precisionMode`` (cameter.cpp:209-234,
    cathermo.cpp:525-553): ``precisionMode`` User takes the widget's precision, else the channel's;
    a negative decimal precision prints "%.Nle"; the exponent is printf's."""
    props = widget.props
    used.update(key for key in ("formatType", "precision", "precisionMode") if key in props)
    kind = _enum(props.get("formatType"), "decimal")
    if kind == "truncated":
        qt_props["caFormatTemplate"] = "%d"
        return
    fmt = _NUMBER_FORMAT.get(kind, "decimal")
    if _enum(props.get("precisionMode"), "Channel") == "User":
        number = _number(props.get("precision", default_precision))
        precision = int(number) if number is not None else default_precision
        if precision < 0 and fmt == "decimal":
            fmt = "exponential"
        qt_props["caPrecision"] = min(abs(precision), _MAX_PRECISION)
        qt_props["caPrecisionFromPV"] = False
    qt_props["caFormat"] = fmt
    if fmt in _EXPONENT_FORMATS:
        qt_props["caExponentForm"] = "printf"


def _gauge_format(widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], used: set[str]) -> None:
    """A gauge's ``valueFormat`` (default "%.1f", egauge.cpp:72) as its ``gaugeFormat``, as written: caQtDM
    prints it with ``asprintf`` and EngString (egauge.cpp:284-300, cagauge.cpp:670-674), so an ``eng``
    template and text with no conversion are kept. One with more than one conversion, or a conversion that
    is not a double's, is undefined behaviour in caQtDM and warns; so does an empty one, which caQtDM prints
    with ``QString::setNum`` (eng_notation.cpp:119-129) and the field cannot state."""
    fmt = widget.props.get("valueFormat", _GAUGE_VALUE_FORMAT)
    if not isinstance(fmt, str):
        return
    conversions = _CONVERSION_RE.findall(fmt.replace("%%", ""))
    if not fmt:
        warnings.append(_uncarried(widget, "valueFormat", repr(fmt), _FORMAT_EFFECT))
        return
    if len(conversions) > 1 or (conversions and conversions[0] not in _DOUBLE_CONVERSIONS):
        warnings.append(_uncarried(widget, "valueFormat", repr(fmt), UNDEFINED_FORMAT_EFFECT))
        return
    used.add("valueFormat")
    qt_props["caGaugeFormat"] = fmt


def _darker(colour: str, factor: int = 125) -> str:
    """Qt's ``QColor::darker(factor)``: the HSV value divided by factor/100."""
    text = colour.lstrip("#")
    r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
    h, s_, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    r2, g2, b2 = colorsys.hsv_to_rgb(h, s_, v * 100 / factor)
    return "#" + "".join(f"{round(c * 255):02x}" for c in (r2, g2, b2)) + text[6:8]


def _thermo_colours(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    """caThermo colours (cathermo.cpp:92-94, 124-160): background (224,224,224), foreground and
    textColor black by default. Static: the bar is ``foreground``, the pipe ``background``
    darker(125), the widget ``background``. Default: the bar is darkRed and the pipe
    lightGray darker(125) (cathermo.cpp:86-87, 132-143), whatever the .ui foreground says."""
    props = widget.props
    colours = {
        key: props[key] if isinstance(props.get(key), str) and props[key].startswith("#") else default
        for key, default in _THERMO_DEFAULTS.items()
    }
    used.update(key for key in _THERMO_DEFAULTS if key in props)
    default_mode = str(props.get("colorMode", "Static")).split("::")[-1] == "Default"
    qt_props["fillColor"] = _THERMO_DEFAULT_MODE_FILL if default_mode else colours["foreground"]
    qt_props["emptyColor"] = _darker(_THERMO_DEFAULT_MODE_PIPE if default_mode else colours["background"])
    qt_props["backgroundColor"] = colours["background"]
    qt_props["foregroundColor"] = colours["textColor"]


# --------------------------------------------------------------------------
# What the gauges carry, and the looks the targets have no place for (egauge.h:58-100)
# --------------------------------------------------------------------------
_FORMAT_EFFECT = "the value shows in the target's default format"
UNDEFINED_FORMAT_EFFECT = "caQtDM's own output is undefined for it; the value shows in the target's default format"
DECAY_TIME_EFFECT = "caQtDM divides by it, so its peak line is undefined; no peak line is drawn"


def _uncarried(widget: CaWidget, prop: str, value: Any, effect: str) -> str:
    number = _number(value)
    if isinstance(number, float) and number.is_integer():
        value = int(number)
    return UNCARRIED_WARNING.format(widget=widget.label, prop=prop, value=value, effect=effect)


def _gauge(widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], used: set[str]) -> None:
    """caLinearGauge / caCircularGauge zones, zone limits, zone colours, scale ticks, reference marker and
    value format. Every ``colorMode`` colours by the alarm limits (egauge.cpp:236-330), in caQtDM's fixed
    zone colours."""
    props = widget.props
    mode = _enum(props.get("colorMode"), "COLORBAR")
    used.add("colorMode")
    qt_props["caZones"] = _GAUGE_ZONES.get(mode, "bands")
    limits = _GAUGE_ZONE_LIMITS.get(_enum(props.get("alarmLimits"), "Channel_Alarms"), "channel")
    if "alarmLimits" in props:
        used.add("alarmLimits")
    qt_props["caZoneLimitsFrom"] = limits
    if limits == "stated":
        stated: dict[str, int | float] = {}
        for key, target, default in _GAUGE_LIMITS:
            number = _number(props.get(key, default))
            stated[target] = number if number is not None else default
            if key in props:
                used.add(key)
        qt_props["caZoneLimits"] = stated
    qt_props.update(_GAUGE_ZONE_COLOURS)
    # A fixed black pen draws the scale, its labels and the value (cagauge.cpp:183-215, 584-586, 639-661).
    qt_props["foregroundColor"] = _GAUGE_PEN
    _gauge_ticks(widget, qt_props, used)
    # egauge.cpp:45-58: the marker is drawn at the reference unless referenceEnabled is false.
    qt_props["caShowReferenceMarker"] = props.get("referenceEnabled") is not False
    reference = _number(props.get("reference", _GAUGE_REFERENCE))
    qt_props["caReference"] = reference if reference is not None else _GAUGE_REFERENCE
    used.update(key for key in ("referenceEnabled", "reference") if key in props)
    _gauge_format(widget, qt_props, warnings, used)


def _gauge_ticks(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    """``numMajorTicks`` majors are ``numMajorTicks - 1`` steps, each split into ``numMinorTicks`` minor steps
    (cagauge.cpp:261-290, 604-616), with each class's constructor defaults (egauge.h:41-43). The setters do
    not clamp (egauge.cpp:218-228); the fields take at least one step."""
    props = widget.props
    major = _number(props.get("numMajorTicks"))
    minor = _number(props.get("numMinorTicks"))
    major = int(major) if major is not None else _GAUGE_MAJOR_TICKS[widget.cls]
    minor = int(minor) if minor is not None else _GAUGE_MINOR_TICKS
    qt_props["caScaleDivisions"] = max(1, major - 1)
    qt_props["caScaleMinorDivisions"] = max(1, minor)
    used.update(key for key in ("numMajorTicks", "numMinorTicks") if key in props)


# --------------------------------------------------------------------------
# caCircularGauge / caMeter -> pv-meter
# --------------------------------------------------------------------------
def _lower_dial(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    used: set[str] = set()
    _channel(widget, ctx, qt_props, warnings)
    _limits(widget, qt_props, used, from_pv_key=False)
    if isinstance(props.get("valueDisplayed"), bool):
        qt_props["showValueLabel"] = props["valueDisplayed"]
        used.add("valueDisplayed")
    label = props.get("label")
    if isinstance(label, str) and label:
        text, found = normalize_text(label)
        warnings.extend(found)
        qt_props["text"] = text
        used.add("label")
    qt_props["caSweepAngle"] = _SWEEP[widget.cls]
    qt_props["caFaceFill"] = _FACE_FILL[widget.cls]
    # cameter.cpp:136, egauge.cpp:47: the scale is drawn unless scaleEnabled is false.
    qt_props["caScaleVisible"] = props.get("scaleEnabled") is not False
    if "scaleEnabled" in props:
        used.add("scaleEnabled")
    if widget.cls == "caMeter":
        qt_props.update(_METER_NEEDLE)
        # cameter.cpp:139-141: precision 0 from the channel, decimal. The colours are the colours step's.
        _number_format(widget, qt_props, used, default_precision=0)
    else:
        _gauge(widget, qt_props, warnings, used)
        # cagauge.cpp:446-480, 592-596, 645-648: an external scale sits outside a smaller ring. It is off unless
        # stated (setExternalScale(false), cagauge.cpp:430); the placement is always stated, as the viewer keys
        # caQtDM's ring and label radii on it.
        external = props.get("externalScale") is True
        qt_props["caScalePlacement"] = "outside" if external else "inside"
        if "externalScale" in props:
            used.add("externalScale")
        # drawColorBar fills the inner circle, under the labels, with the window colour (cagauge.cpp:543-548).
        qt_props["caFaceColor"] = QT_DEFAULT_PALETTE["Window"]
    _dial_scale_font(widget, qt_props)
    return _node(widget, "PyDMAnalogIndicator", "pv-meter", qt_props, warnings, used)


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caLed": _lower_led,
    "caByte": _lower_byte,
    "caByteController": _lower_byte,
    "caThermo": _lower_bar,
    "caLinearGauge": _lower_bar,
    "caCircularGauge": _lower_dial,
    "caMeter": _lower_dial,
}
