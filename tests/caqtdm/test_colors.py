"""Tests for the colours step (:mod:`pydmconverter.caqtdm.colors`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import colors
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import SourceNode
from tests.caqtdm.ui_xml import color as _color, double as _double, enum as _enum, geom as _geom, string as _str

GREEN, YELLOW, RED = "#00cd00", "#ffff00", "#ff0000"
SEVERITY = [
    {"expression": "severity({0})==0", "value": GREEN},
    {"expression": "severity({0})==1", "value": YELLOW},
    {"expression": "severity({0})==2", "value": RED},
]
# INVALID (severity 3) is AL_WHITE: caled.cpp:106-109, calineedit.cpp:663-672.
WHITE = "#ffffff"
SEVERITY_INVALID = [*SEVERITY, {"expression": "severity({0})==3", "value": WHITE}]


FG = _color("foreground", 0, 0, 255)
BG = _color("background", 255, 255, 200)


def _ui(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n'
    )


def _widget(cls: str, props: str, name: str = "w") -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(10, 10, 120, 40)}{props}</widget>'


def _node(tmp_path: Path, cls: str, props: str) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(_ui(_widget(cls, props)), encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def _rules(node: dict) -> dict[str, dict]:
    return {rule["targetProperty"]: rule for rule in node.get("rules", [])}


# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
def test_alarm_colours_are_caqtdm_fixed_colours():
    assert colors.ALARM_COLOURS == {0: GREEN, 1: YELLOW, 2: RED}


def test_default_mode_table():
    default = {"caLineEdit", "caTextEntry", "caLineDraw", "caMultiLineString", "caToggleButton", "caMenu", "caChoice"}
    assert {cls for cls, mode in colors.DEFAULT_MODES.items() if mode == "Default"} == default
    for cls in (
        "caLabel",
        "caLabelVertical",
        "caGraphics",
        "caPolyLine",
        "caNumeric",
        "caApplyNumeric",
        "caSpinbox",
        "caLed",
        "caByte",
        "caMeter",
        "caSlider",
        "caThermo",
        "caMessageButton",
    ):
        assert colors.DEFAULT_MODES[cls] == "Static"


# --------------------------------------------------------------------------
# Readouts
# --------------------------------------------------------------------------
@pytest.mark.requirement(4)
def test_readout_alarm_static_recolours_foreground(tmp_path):
    node = _node(
        tmp_path, "caLineEdit", _str("channel", "SR:I") + _enum("colorMode", "caLineEdit::Alarm_Static") + FG + BG
    )
    rule = _rules(node)["foregroundColor"]
    assert rule["pvs"] == [{"name": "SR:I", "trigger": True}]
    assert rule["conditions"] == SEVERITY_INVALID
    assert rule["default"] == "#0000ff"
    assert node["props"]["backgroundColor"] == "#ffffc8"
    assert "backgroundColor" not in _rules(node)


def test_readout_on_background_recolours_background(tmp_path):
    props = _str("channel", "SR:I") + _enum("colorMode", "caLineEdit::Alarm_Static")
    props += _enum("alarmHandling", "caLineEdit::onBackground") + FG + BG
    node = _node(tmp_path, "caLineEdit", props)
    assert set(_rules(node)) == {"backgroundColor"}
    assert _rules(node)["backgroundColor"]["default"] == "#ffffc8"


def test_readout_alarm_default_uses_fallback_for_the_rest(tmp_path):
    node = _node(tmp_path, "caLineDraw", _str("channel", "SR:I") + _enum("colorMode", "caLineDraw::Alarm_Default") + FG)
    assert node["props"]["foregroundColor"] == colors.FALLBACK_FOREGROUND
    assert node["props"]["backgroundColor"] == colors.FALLBACK_BACKGROUND
    assert _rules(node)["foregroundColor"]["default"] == colors.FALLBACK_FOREGROUND


def test_readout_without_colormode_shows_fallback_colours(tmp_path):
    node = _node(tmp_path, "caLineEdit", _str("channel", "SR:I") + FG + BG)
    assert node["props"]["foregroundColor"] == colors.FALLBACK_FOREGROUND
    assert node["props"]["backgroundColor"] == colors.FALLBACK_BACKGROUND
    assert "rules" not in node or node["rules"] == []


def test_readout_static_keeps_saved_colours_without_rule(tmp_path):
    node = _node(tmp_path, "caLineEdit", _str("channel", "SR:I") + _enum("colorMode", "caLineEdit::Static") + FG + BG)
    assert node["props"]["foregroundColor"] == "#0000ff"
    assert not node.get("rules")


def test_user_limits_is_major_outside_min_max(tmp_path):
    props = (
        _str("channel", "SR:T")
        + _enum("colorMode", "caLineEdit::Alarm_Static")
        + _enum("limitsMode", "caLineEdit::User")
    )
    props += _double("minValue", 10.0) + _double("maxValue", -2.5) + FG
    rule = _rules(_node(tmp_path, "caLineEdit", props))["foregroundColor"]
    assert rule["conditions"] == [{"expression": "({0} < -2.5) or ({0} > 10)", "value": RED}]
    assert rule["default"] == GREEN


@pytest.mark.parametrize(
    ("cls", "stated", "expected"),
    [
        ("caSlider", "", "({0} < -50) or ({0} > 50)"),
        ("caSlider", "maxValue", "({0} < -50) or ({0} > 7)"),
        ("caThermo", "", "({0} < 0) or ({0} > 100)"),
        ("caLineEdit", "maxValue", "({0} < 0) or ({0} > 7)"),
        ("caLineDraw", "", "({0} < 0) or ({0} > 0)"),
        ("caTextEntry", "maxValue", "({0} < 0) or ({0} > 7)"),
    ],
)
def test_user_limit_the_ui_omits_is_the_class_default(tmp_path, cls, stated, expected):
    """caQtDM checks the value against its constructor's limit (caslider.cpp:117-118, calineedit.cpp:109-110,
    calinedraw.cpp:82-83; caThermo keeps the 0..100 of its Qwt base)."""
    props = _str("channel", "SR:T") + _enum("colorMode", f"{cls}::Alarm_Static")
    for mode in ("lowLimitMode", "highLimitMode") if cls == "caSlider" else ("limitsMode",):
        props += _enum(mode, f"{cls}::User")
    if stated:
        props += _double(stated, 7.0)
    node = _node(tmp_path, cls, props)
    assert [rule["conditions"][0]["expression"] for rule in _rules(node).values()] == [expected]
    assert not any("user limits is not carried" in w for w in node.get("warnings", []))


def test_user_limits_without_numbers_warns(tmp_path):
    props = (
        _str("channel", "SR:T")
        + _enum("colorMode", "caLineEdit::Alarm_Static")
        + _enum("limitsMode", "caLineEdit::User")
    )
    props += _str("minValue", "low")
    node = _node(tmp_path, "caLineEdit", props)
    assert not node.get("rules")
    assert any("user limits is not carried" in w for w in node.get("warnings", []))


def test_soft_channel_shows_no_alarm_green_without_a_warning(tmp_path):
    """A local channel never has a severity, so caQtDM shows it
    NO_ALARM (mutexKnobData.cpp:323-343 sets value and connection only; internal_channel.cpp:554-560),
    green on the recoloured side (calineedit.cpp alarm colours, alarmdefs.h AL_GREEN). The colour is
    carried statically."""
    props = _str("channel", "loc://x") + _enum("colorMode", "caLineEdit::Alarm_Static")
    node = _node(tmp_path, "caLineEdit", props)
    assert not node.get("rules")
    assert node["props"]["foregroundColor"] == colors.ALARM_COLOURS[0]
    assert not any("no alarm severity" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(
    ("cls", "mode", "prop"), [("caTextEntry", "Alarm_Default", "foregroundColor"), ("caLed", "Alarm", None)]
)
def test_computed_soft_channel_shows_no_alarm_green_without_a_warning(tmp_path, cls, mode, prop):
    """archiveTest.ui catextentry_37 on calcVarX: a caCalc's variable is a soft channel like any other, with no
    severity (mutexKnobData.cpp:323-343), so caQtDM shows it NO_ALARM. The warning named the calc:// URL computing
    it and claimed a loss caQtDM does not have."""
    calc = (
        f'<widget class="caCalc" name="calc">{_geom(10, 200, 100, 20)}{_str("variable", "calcVarX")}'
        f"{_str('calc', 'A*2')}{_str('channel', 'SR:A')}</widget>"
    )
    body = _widget(cls, _str("channel", "calcVarX") + _enum("colorMode", f"{cls}::{mode}"), name="entry") + calc
    path = tmp_path / "screen.ui"
    path.write_text(_ui(body), encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    node = wire["root"]["children"][0]
    warnings = [w for n in wire["root"]["children"] for w in n.get("warnings", [])]
    assert not any("calc://" in w for w in warnings)
    assert not any("no alarm severity" in w for w in warnings)
    assert not node.get("rules")
    if prop:
        assert node["props"][prop] == colors.ALARM_COLOURS[0]


def test_byte_on_a_local_channel_draws_its_true_bits_green(tmp_path):
    """caByte in Alarm mode paints its true bits in the severity colour
    (cabyte.cpp:138-154); a local channel is always NO_ALARM, so they are AL_GREEN, carried
    statically with no rule and no "no alarm severity" warning."""
    props = _str("channel", "loc://myMask") + _enum("colorMode", "caByte::Alarm")
    node = _node(tmp_path, "caByte", props)
    assert "onColor" not in _rules(node)
    assert node["props"]["onColor"] == colors.ALARM_COLOURS[0]
    assert not any("no alarm severity" in w for w in node.get("warnings", []))


def test_colmode_alias_is_read(tmp_path):
    node = _node(
        tmp_path, "caLabel", _str("text", "x") + _str("channel", "SR:S") + _enum("colMode", "caLabel::Alarm") + FG
    )
    assert "foregroundColor" in _rules(node)


# --------------------------------------------------------------------------
# Labels and graphics
# --------------------------------------------------------------------------
def test_label_alarm_without_channel_warns(tmp_path):
    node = _node(tmp_path, "caLabel", _str("text", "x") + _enum("colorMode", "caLabel::Alarm") + FG)
    assert not node.get("rules")
    assert any("has no channel" in w for w in node.get("warnings", []))


def test_label_without_colormode_keeps_saved_colours(tmp_path):
    node = _node(tmp_path, "caLabel", _str("text", "x") + _str("channel", "SR:S") + FG + BG)
    assert node["props"]["foregroundColor"] == "#0000ff"
    assert node["props"]["backgroundColor"] == "#ffffc8"
    assert not node.get("rules")


def test_graphics_alarm_recolours_fill_and_line(tmp_path):
    props = _str("channel", "SR:S") + _enum("colorMode", "caGraphics::Alarm") + _enum("form", "caGraphics::Rectangle")
    props += _enum("fillstyle", "caGraphics::Filled") + FG + _color("lineColor", 1, 2, 3)
    rules = _rules(_node(tmp_path, "caGraphics", props))
    assert set(rules) == {"fillColor", "lineColor"}
    assert rules["lineColor"]["default"] == "#010203"
    assert rules["fillColor"]["conditions"] == SEVERITY_INVALID


# --------------------------------------------------------------------------
# Inputs, indicators, buttons
# --------------------------------------------------------------------------
@pytest.mark.parametrize("cls", ["caNumeric", "caApplyNumeric", "caSpinbox", "caMenu", "caChoice", "caSlider"])
def test_inputs_recolour_background(tmp_path, cls):
    node = _node(tmp_path, cls, _str("channel", "SR:S") + _enum("colorMode", f"{cls}::Alarm") + FG + BG)
    assert set(_rules(node)) == {"backgroundColor"}


def test_message_button_recolours_background(tmp_path):
    props = _str("channel", "SR:S") + _enum("colorMode", "caMessageButton::Alarm") + FG + BG
    node = _node(tmp_path, "caMessageButton", props)
    assert _rules(node)["backgroundColor"]["conditions"] == SEVERITY_INVALID


# caToggleButton: connected, caQtDM calls setColors(thisBackColor, c), so the alarm colour is the text
# and the background keeps its colour (catogglebutton.cpp:130-157). Disconnected, setColors(c, c) is
# white on white; like every other class, that is the viewer's disconnected look, not a rule.
# Every caToggleButton is a pv-checkbox, values like 2 included; the single rule is the text,
# so the alarm never moves onto the background.
@pytest.mark.parametrize("extra", ["", _str("trueValue", "2")], ids=["default-values", "stated-values"])
def test_toggle_alarm_recolours_the_text(tmp_path, extra):
    props = _str("channel", "SR:S") + _enum("colorMode", "caToggleButton::Alarm") + FG + BG + extra
    node = _node(tmp_path, "caToggleButton", props)
    assert node["type"] == "pv-checkbox"
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "foregroundColor"
    assert rule["conditions"] == SEVERITY_INVALID
    assert rule["default"] == "#0000ff"
    assert not any("colorMode" in w for w in node.get("warnings", []))


def test_slider_with_user_limits_checks_the_value(tmp_path):
    props = (
        _str("channel", "SR:S") + _enum("colorMode", "caSlider::Alarm_Static") + _enum("limitsMode", "caSlider::User")
    )
    props += _double("minValue", 1.0) + _double("maxValue", 9.0)
    rule = _rules(_node(tmp_path, "caSlider", props))["backgroundColor"]
    assert rule["conditions"] == [{"expression": "({0} < 1) or ({0} > 9)", "value": RED}]


def test_thermo_alarm_mode_is_the_tanks_alarm_sensitive(tmp_path):
    """The bar fill takes the severity colour through the pv-tank's alarmSensitive, not a severity
    rule; the foreground stays the static fill colour."""
    node = _node(tmp_path, "caThermo", _str("channel", "SR:L") + _enum("colorMode", "caThermo::Alarm_Static") + FG)
    assert node["props"]["alarmSensitive"] is True
    assert node["props"]["fillColor"] == "#0000ff"
    assert "fillColor" not in _rules(node)


def test_led_alarm_replaces_states_and_value_rule(tmp_path):
    props = (
        _str("channel", "SR:S")
        + _enum("colorMode", "caLed::Alarm")
        + _str("trueValue", "on")
        + _str("falseValue", "off")
    )
    node = _node(tmp_path, "caLed", props)
    assert node["props"].get("states", []) == []
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "fallbackColor"
    assert rule["conditions"] == SEVERITY_INVALID


def test_byte_recolours_true_bit(tmp_path):
    node = _node(tmp_path, "caByte", _str("channel", "SR:B") + _enum("colorMode", "caByte::Alarm"))
    rule = _rules(node)["onColor"]
    # Disconnected: the true-bit colour caByte has without a severity, Qt::blue (cabyte.cpp:55).
    assert rule["default"] == "#0000ff"


# caMeter: the alarm colour is the palette Base, the dial face; Window, around the dial, is a darker
# shade of it, and the scale text a light one unless the .ui fixes the scale colour
# (cameter.cpp:313-327, 363-399). The viewer paints a pv-meter's backgroundColor behind the dial.
METER_SCALE_FIXED = '<property name="scaleDefaultColor"><bool>false</bool></property>' + _color("scaleColor", 0, 0, 255)


def test_meter_alarm_colours_the_dial_face(tmp_path):
    """The alarm mode is the meter's alarmSensitive: the face takes the severity colour and the
    surround a darker shade of it (cameter.cpp:313-327, 363-399), white when disconnected. Every alarm
    colour's scale shade, darker(200).lighter(800), is white; the value keeps baseColor's shade."""
    node = _node(tmp_path, "caMeter", _str("channel", "SR:I") + _enum("colorMode", "caMeter::Alarm"))
    assert not node.get("rules")
    assert node["props"]["alarmSensitive"] is True
    assert (node["props"]["foregroundColor"], node["props"]["valueColor"]) == ("#ffffff", "#ffffff")
    assert not {"faceColor", "backgroundColor"} & set(node["props"])
    assert "warnings" not in node


def test_meter_alarm_states_a_fixed_scale_colour(tmp_path):
    """scaleDefaultColor false: caQtDM draws the scale and the value in scaleColor, whatever the
    alarm state (cameter.cpp:196-200, 320-324)."""
    props = _str("channel", "SR:I") + _enum("colorMode", "caMeter::Alarm") + METER_SCALE_FIXED
    node = _node(tmp_path, "caMeter", props)
    assert not node.get("rules")
    assert node["props"]["alarmSensitive"] is True
    assert (node["props"]["foregroundColor"], node["props"]["valueColor"]) == ("#0000ff", "#0000ff")
    assert "warnings" not in node


def test_meter_alarm_on_a_soft_channel_is_alarm_sensitive(tmp_path):
    props = _str("channel", "loc://x") + _enum("colorMode", "caMeter::Alarm") + METER_SCALE_FIXED
    node = _node(tmp_path, "caMeter", props)
    assert not node.get("rules")
    assert node["props"]["alarmSensitive"] is True
    assert not any(w.startswith("w: colorMode") for w in node.get("warnings", []))


# Qt's QColor::darker / lighter, as computed by PyQt5 (Qt 5.15): (colour, .darker(150), then
# .darker(150).darker(200).lighter(800), and .darker(200).lighter(800)).
QT_SHADES = [
    ("#a0a0a4", "#6b6b6d", "#ffffff", "#ffffff"),
    ("#000000", "#000000", "#000000", "#000000"),
    ("#0000ff", "#0000aa", "#ffffff", "#ffffff"),
    ("#ffff00", "#aaaa00", "#ffffff", "#ffffff"),
    ("#202040", "#15152b", "#5555ab", "#8080ff"),
    ("#c8c8c8", "#858585", "#ffffff", "#ffffff"),
]


@pytest.mark.parametrize(("colour", "face", "face_text", "text"), QT_SHADES)
def test_qt_shades_match_qcolor(colour, face, face_text, text):
    assert colors.qt_shade(colour, ("darker", 150)) == face
    assert colors.qt_shade(colour, ("darker", 150), ("darker", 200), ("lighter", 800)) == face_text
    assert colors.qt_shade(colour, ("darker", 200), ("lighter", 800)) == text


# A Static caMeter: every connected state paints the palette of baseColor.darker(150)
# (cameter.cpp:363-399, colorTheme 313-327): the face (Base) is that colour, the scale (Text) its
# darker(200).lighter(800) unless scaleColor is fixed, and the value text (drawScaleContents,
# cameter.cpp:196-200) baseColor.darker(200).lighter(800) or the fixed scaleColor.
def _meter_ir(tmp_path: Path, props: str):
    path = tmp_path / "screen.ui"
    path.write_text(_ui(_widget("caMeter", props)), encoding="utf-8")
    (node,) = caqtdm_file_to_ir(path).root.children
    return node


def _dial(node: dict) -> tuple[str, str, str, str]:
    p = node["props"]
    return (p["faceColor"], p["backgroundColor"], p["foregroundColor"], p["valueColor"])


def test_static_meter_draws_caqtdm_default_grey_dial(tmp_path):
    """No baseColor: Qt::gray, a #6b6b6d face in a #474749 surround (PyQt5:
    QColor(Qt::gray).darker(150).darker(150)), with a white scale and value."""
    node = _node(tmp_path, "caMeter", _str("channel", "SR:I"))
    assert not node.get("rules")
    assert _dial(node) == ("#6b6b6d", "#474749", "#ffffff", "#ffffff")
    assert "alarmSensitive" not in node["props"]
    assert "warnings" not in node


def test_static_meter_states_its_face_and_fixed_scale_colour(tmp_path):
    props = _str("channel", "SR:I") + _color("baseColor", 0, 0, 255) + METER_SCALE_FIXED
    node = _node(tmp_path, "caMeter", props)
    assert not node.get("rules")
    assert _dial(node) == ("#0000aa", "#000071", "#0000ff", "#0000ff")
    assert "warnings" not in node
    dropped = _meter_ir(tmp_path, props).dropped_props
    assert not {"baseColor", "scaleColor", "scaleDefaultColor"} & set(dropped)


def test_static_meter_states_the_value_shade_apart_from_the_scale(tmp_path):
    """The scale and the value take different shades of a dark baseColor: both are stated."""
    node = _node(tmp_path, "caMeter", _str("channel", "SR:I") + _color("baseColor", 32, 32, 64))
    assert _dial(node) == ("#15152b", "#0e0e1c", "#5555ab", "#8080ff")
    assert "warnings" not in node


def test_static_meter_shades_keep_the_base_colour_alpha(tmp_path):
    """QColor::darker / lighter keep the alpha: a translucent baseColor (tests.ui cameter, alpha 100)
    gives a translucent face, surround, scale and value (PyQt5: #6415152b, #640e0e1c, #645555ab, #648080ff)."""
    base = (
        '<property name="baseColor"><color alpha="100"><red>32</red><green>32</green><blue>64</blue></color></property>'
    )
    node = _node(tmp_path, "caMeter", _str("channel", "SR:I") + base)
    assert _dial(node) == ("#15152b64", "#0e0e1c64", "#5555ab64", "#8080ff64")


# The needle has a palette of its own, set once in the constructor: QwtDialSimpleNeedle(Arrow, true,
# Qt::red, QColor(Qt::gray).lighter(130)) (cameter.cpp:132). Qwt fills the arrow with its Mid (red) and
# the knob with its Base; colorTheme never touches it, so both are the same in every mode.
@pytest.mark.parametrize("mode", ["Static", "Alarm"])
def test_meter_needle_is_red_on_a_light_grey_knob(tmp_path, mode):
    node = _node(tmp_path, "caMeter", _str("channel", "SR:I") + _enum("colorMode", f"caMeter::{mode}"))
    assert node["props"]["needleColor"] == "#ff0000"
    assert node["props"]["knobColor"] == "#d0d0d5"


def test_circular_gauge_states_no_needle_colour(tmp_path):
    """caCircularGauge draws its own needle (egauge.cpp); only caMeter's is stated."""
    node = _node(tmp_path, "caCircularGauge", _str("channel", "SR:I"))
    assert not {"needleColor", "knobColor"} & set(node["props"])


def test_input_default_mode_uses_fallback(tmp_path):
    node = _node(tmp_path, "caMenu", _str("channel", "SR:M") + FG + BG)
    assert node["props"]["backgroundColor"] == colors.FALLBACK_BACKGROUND
    assert node["props"]["foregroundColor"] == colors.FALLBACK_FOREGROUND


# --------------------------------------------------------------------------
# INVALID severity
# --------------------------------------------------------------------------
def _invalid(rule: dict) -> list[str]:
    return [c["value"] for c in rule["conditions"] if c["expression"] == "severity({0})==3"]


def test_led_invalid_severity_is_white(tmp_path):
    """caled.cpp:106-109: INVALID_ALARM (and NOTCONNECTED) set AL_WHITE."""
    node = _node(tmp_path, "caLed", _str("channel", "SR:I") + _enum("colorMode", "caLed::Alarm"))
    (rule,) = node["rules"]
    assert _invalid(rule) == [WHITE]


@pytest.mark.parametrize("cls", ["caLineEdit", "caMultiLineString"])
def test_readout_invalid_is_white_only_in_alarm_static(tmp_path, cls):
    """calineedit.cpp:663-672 / camultilinestring.cpp:324-333: INVALID turns a readout white in
    Alarm_Static; in Alarm_Default it keeps its initial colours, which is the rule's default."""
    static = _node(tmp_path, cls, _str("channel", "SR:I") + _enum("colorMode", f"{cls}::Alarm_Static") + FG + BG)
    assert _invalid(_rules(static)["foregroundColor"]) == [WHITE]
    default = _node(tmp_path, cls, _str("channel", "SR:I") + _enum("colorMode", f"{cls}::Alarm_Default") + FG + BG)
    (rule,) = default["rules"]
    assert _invalid(rule) == []
    assert rule["conditions"] == SEVERITY


# --- A .ui QFrame frame as the node's resting outline -------------------------------


def _framed(props: dict) -> tuple[CaWidget, SourceNode]:
    widget = CaWidget(cls="caNumeric", name="n", props=props, geometry=(0, 0, 80, 30), in_layout=False, element=None)
    return widget, SourceNode(qt_class="PyDMSpinbox", registry_id="pv-spinbox", geometry=(0, 0, 80, 30))


@pytest.mark.parametrize(
    ("shape", "shadow", "props", "outline"),
    [
        ("Box", "Plain", {"lineWidth": 2}, {"outlineColor": "#000000", "outlineWidth": 2}),
        # Raised is lit above, which no outline draws: one solid line in the palette's dark shade.
        ("Panel", "Raised", {}, {"outlineColor": "#9f9f9f", "outlineWidth": 1}),
        # Sunken is shaded above: the two-toned outline, dark above and left.
        ("Panel", "Sunken", {"lineWidth": 2}, {"outlineColor": "#efefef", "outlineWidth": 2, "outlineStyle": "outset"}),
        # StyledPanel is Fusion's PE_Frame: 1 px in window.darker(140).lighter(108), whatever shadow and width.
        ("StyledPanel", "Sunken", {"lineWidth": 4}, {"outlineColor": "#b8b8b8", "outlineWidth": 1}),
        ("StyledPanel", "Raised", {"lineWidth": 0}, {"outlineColor": "#b8b8b8", "outlineWidth": 1}),
        ("Box", "Plain", {"lineWidth": 0}, {"outlineWidth": 0}),
    ],
)
def test_frame_outline_states_the_ui_frame(shape, shadow, props, outline):
    widget, node = _framed(props)
    assert colors.frame_outline(widget, node, shape, shadow) is True
    assert node.node_props == outline


@pytest.mark.parametrize("shape", ["NoFrame", "HLine", "VLine"])
def test_frame_outline_states_nothing_without_a_box_frame(shape):
    widget, node = _framed({})
    assert colors.frame_outline(widget, node, shape, "Plain") is False
    assert node.node_props == {}


@pytest.mark.parametrize(
    ("cls", "chain"),
    [
        # cacartesianplot.h:63 / castripplot.h:75 : QwtPlot; qwt_plot.h QwtPlot : QFrame.
        ("caCartesianPlot", ["caCartesianPlot", "QwtPlot", "QFrame", "QWidget"]),
        ("caStripPlot", ["caStripPlot", "QwtPlot", "QFrame", "QWidget"]),
        # caspinbox.h:33 : SNumeric; snumeric.h:53 : QFrame. canumeric.h:33 : ENumeric; enumeric.h:51 : QFrame.
        ("caSpinbox", ["caSpinbox", "SNumeric", "QFrame", "QWidget"]),
        ("caNumeric", ["caNumeric", "ENumeric", "QFrame", "QWidget"]),
        # calabel.h:32 : ESimpleLabel; esimplelabel.h:55 : QLabel.
        ("caLabel", ["caLabel", "ESimpleLabel", "QLabel", "QFrame", "QWidget"]),
        # cameter.h:46 : QwtDial (qwt_dial.cpp:124-125, qwt_abstract_slider.cpp:91-92, qwt_abstract_scale.cpp:57-58).
        ("caMeter", ["caMeter", "QwtDial", "QwtAbstractSlider", "QwtAbstractScale", "QWidget"]),
        ("caMessageButton", ["caMessageButton", "EPushButton", "QPushButton", "QAbstractButton", "QWidget"]),
        ("caRelatedDisplay", ["caRelatedDisplay", "caRowColMenu", "QWidget"]),
    ],
)
def test_class_chain_follows_the_caqtdm_and_qwt_sources(cls, chain):
    """A type selector matches the widget's class and every base class, so the chain is read from the sources."""
    assert colors.class_chain(cls) == chain
