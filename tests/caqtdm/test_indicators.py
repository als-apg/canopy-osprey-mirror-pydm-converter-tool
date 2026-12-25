"""caQtDM indicators -> Screen IR.

caLed compares its channel with trueValue / falseValue and shows trueColor, falseColor or
undefinedColor; defaults "1", "0", red, gray, black (caled.cpp:30-38, lib:7027-7090). caByte
shows bits startBit..endBit (cabyte.h:41-61); caByteController is a grid of bit buttons that each
toggle and write their bit (lib:8021-8040). caThermo / caLinearGauge are filled bars (cathermo.h:46-99,
cagauge.h:65-72); caCircularGauge / caMeter are dials (egauge.h:58-100, cameter.h:50-84).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaWidget, parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import indicators
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import SourceNode
from tests.caqtdm.ui_xml import (
    boolean as _bool,
    color as _color,
    double as _double,
    enum as _enum,
    geom as _geom,
    number as _num,
    string as _str,
)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _widget(cls: str, props: str, name: str = "w") -> str:
    # Fixtures rule: the colour classes say colorMode Static, so the colours step leaves them be.
    mode = _enum("colorMode", f"{cls}::Static") if cls in indicators._COLOUR_STEP_CLASSES else ""
    return f'<widget class="{cls}" name="{name}">{_geom(10, 10, 100, 40)}{mode}{props}</widget>'


def _convert(path: Path) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _only(tmp_path: Path, body: str) -> dict:
    (child,) = _convert(_write(tmp_path, body))["root"]["children"]
    return child


def _lower(tmp_path: Path, body: str) -> tuple[SourceNode, Context]:
    """Lower the screen's first widget directly, to see the SourceNode (dropped_props, rules)."""
    screen = parse_caqtdm_ui(_write(tmp_path, body))
    widget: CaWidget = screen.root.children[0]
    ctx = Context(screen=screen)
    node = indicators.LOWERERS[widget.cls](widget, ctx)
    assert node is not None
    return node, ctx


def test_registers_exactly_the_indicator_classes():
    assert set(indicators.LOWERERS) == {
        "caLed",
        "caByte",
        "caByteController",
        "caThermo",
        "caLinearGauge",
        "caCircularGauge",
        "caMeter",
    }


# --------------------------------------------------------------------------
# caLed
# --------------------------------------------------------------------------
def test_led_numeric_values_become_states(tmp_path):
    props = (
        _str("channel", "DEV:LED")
        + _str("trueValue", "3")
        + _str("falseValue", "2.5")
        + _color("trueColor", 0, 255, 0)
        + _color("falseColor", 0, 0, 255)
        + _color("undefinedColor", 255, 255, 0)
    )
    node = _only(tmp_path, _widget("caLed", props))
    assert node["type"] == "pv-multi-state-led"
    assert node["props"]["pv"] == "DEV:LED"
    assert node["props"]["states"] == [
        {"value": 3, "label": "", "color": "#00ff00"},
        {"value": 2.5, "label": "", "color": "#0000ff"},
    ]
    assert node["props"]["fallbackColor"] == "#ffff00"
    assert "rules" not in node


def test_led_defaults(tmp_path):
    node = _only(tmp_path, _widget("caLed", _str("channel", "DEV:LED")))
    assert node["props"]["states"] == [
        {"value": 1, "label": "", "color": "#ff0000"},
        {"value": 0, "label": "", "color": "#a0a0a4"},
    ]
    assert node["props"]["fallbackColor"] == "#000000"


def test_led_number_values_from_number_properties(tmp_path):
    props = _str("channel", "X") + _num("trueValue", 5) + _num("falseValue", 4)
    node = _only(tmp_path, _widget("caLed", props))
    assert [s["value"] for s in node["props"]["states"]] == [5, 4]


def test_led_text_values_use_a_colour_rule(tmp_path):
    props = (
        _str("channel", "DEV:MODE")
        + _str("trueValue", "ON")
        + _str("falseValue", "OFF")
        + _color("trueColor", 0, 255, 0)
        + _color("falseColor", 0, 0, 255)
    )
    node, _ = _lower(tmp_path, _widget("caLed", props))
    (rule,) = node.rules
    assert rule.target_property == "fallbackColor"
    assert rule.pvs == [("DEV:MODE", True)]
    assert rule.conditions == [('{0} == "ON"', "#00ff00"), ('{0} == "OFF"', "#0000ff")]
    assert rule.default == "#000000"
    assert node.qt_props["states"] == []
    assert any("not all numbers" in w for w in node.warnings)
    wire = _only(tmp_path, _widget("caLed", props))
    assert wire["rules"][0]["targetProperty"] == "fallbackColor"


def test_led_mixed_values_rule_compares_numbers_as_numbers(tmp_path):
    props = _str("channel", "C") + _str("trueValue", "ON") + _str("falseValue", "0")
    node, _ = _lower(tmp_path, _widget("caLed", props))
    assert [expr for expr, _ in node.rules[0].conditions] == ['{0} == "ON"', "{0} == 0"]


def test_led_without_channel_has_no_rule_and_no_pv(tmp_path):
    node, _ = _lower(tmp_path, _widget("caLed", _str("trueValue", "ON")))
    assert node.rules == []
    assert "channel" not in node.qt_props


def test_led_dropped_and_consumed(tmp_path):
    props = _str("channel", "C") + _num("ledWidth", 10) + _str("visibility", "StaticV") + _num("spacing", 1)
    node, _ = _lower(tmp_path, _widget("caLed", props))
    assert node.dropped_props == ["spacing"]


def test_led_is_drawn_at_its_led_size_centred(tmp_path):
    """ELed paints ledWidth x ledHeight (default 18) centred in the widget, square while
    gradientEnabled (default true) (eled.cpp:38-43, 73-101): a 100x40 caLed with ledWidth 30,
    ledHeight 30 is a 30x30 LED in the middle, drawn with its gradient and no warning."""
    props = _str("channel", "C") + _num("ledWidth", 30) + _num("ledHeight", 30)
    node = _only(tmp_path, _widget("caLed", props))
    assert node["geometry"] == {"x": 45, "y": 15, "width": 30, "height": 30}
    assert node["props"]["gradient"] is True
    assert "warnings" not in node


@pytest.mark.parametrize(
    ("prop", "gradient"), [("", True), (_bool("gradientEnabled", True), True), (_bool("gradientEnabled", False), False)]
)
def test_led_gradient_is_gradient_enabled(tmp_path, prop, gradient):
    """ELed shades the LED while gradientEnabled, default true (eled.cpp:41, 104-110): the LED's ``gradient``."""
    node, _ = _lower(tmp_path, _widget("caLed", _str("channel", "C") + prop))
    assert node.qt_props["caGradient"] is gradient
    assert "gradientEnabled" not in node.dropped_props
    assert node.warnings == []


def test_led_default_size_and_scale_contents(tmp_path):
    """Default 18x18 (eled.cpp:38); scaleContents fills the widget less 1 px a side, and without a
    gradient the LED keeps its own aspect (eled.cpp:80-92)."""
    node = _only(tmp_path, _widget("caLed", _str("channel", "C")))
    assert node["geometry"] == {"x": 51, "y": 21, "width": 18, "height": 18}
    props = _str("channel", "C") + _bool("scaleContents", True) + _bool("gradientEnabled", False)
    node = _only(tmp_path, _widget("caLed", props))
    assert node["geometry"] == {"x": 11, "y": 11, "width": 98, "height": 38}
    assert not any("gradient" in w for w in node.get("warnings", []))


def test_led_rectangular_border_and_no_text_in_the_undefined_state(tmp_path):
    """caled_2 (tests.ui L4939) is rectangular; caQtDM draws the undefined colour with no
    text (caled.cpp:77-86), so the fallback label is empty, never the viewer's default."""
    props = _str("channel", "W") + _bool("rectangular", True) + _color("borderColor", 1, 2, 3)
    node = _only(tmp_path, _widget("caLed", props))
    p = node["props"]
    assert p["square"] is True
    assert p["lineColor"] == "#010203"
    assert p["fallbackLabel"] == ""


def test_led_border_is_black_unless_stated(tmp_path):
    """ELed's border colour is black (eled.cpp:52) and outlines the LED in every mode, the gradients
    ending on it at stop 1 (eled.cpp:104-136); the viewer's own default rim is a mid grey."""
    node = _only(tmp_path, _widget("caLed", _str("channel", "W")))
    assert node["props"]["lineColor"] == "#000000"


def test_led_round_by_default_and_fallback_label_empty(tmp_path):
    node = _only(tmp_path, _widget("caLed", _str("channel", "W")))
    assert "square" not in node["props"] or node["props"]["square"] is False
    assert node["props"]["fallbackLabel"] == ""


def test_led_is_not_a_writer(tmp_path):
    _, ctx = _lower(tmp_path, _widget("caLed", _str("channel", "C")))
    assert ctx.writers == {}


# --------------------------------------------------------------------------
# caByte / caByteController
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("start", "end", "bits", "shift"),
    [(0, 15, 16, 0), (4, 7, 4, 4), (3, 3, 1, 3), (8, 2, 1, 0), (0, 40, 32, 0)],
)
def test_byte_bit_count_and_shift(tmp_path, start, end, bits, shift):
    """caByte's setters clamp the range (cabyte.cpp:169-196): a reversed one is bit 0 alone, more than 32
    bits are bits 0 to 31."""
    props = _str("channel", "DEV:WORD") + _num("startBit", start) + _num("endBit", end)
    node = _only(tmp_path, _widget("caByte", props))
    assert node["type"] == "pv-byte-led"
    assert node["props"]["pv"] == "DEV:WORD"
    assert node["props"]["numBits"] == bits
    assert node["props"]["shift"] == shift


@pytest.mark.parametrize(
    ("props", "start", "end"),
    [
        # endBit first: end 2 then start 8 gives no bit, so bit 0 alone.
        (_num("endBit", 2) + _num("startBit", 8), 0, 0),
        # startBit 8 against the default end 31, then endBit 2: again bit 0 alone.
        (_num("startBit", 8) + _num("endBit", 2), 0, 0),
        # startBit 20 against end 31 is 12 bits; then endBit 60 is 41 bits, so bits 0 to 31.
        (_num("startBit", 20) + _num("endBit", 60), 0, 31),
        # endBit 40 against start 0 is 41 bits, bits 0 to 31; startBit 10 then gives 10..31.
        (_num("endBit", 40) + _num("startBit", 10), 10, 31),
    ],
)
def test_byte_reversed_range_is_clamped_as_caqtdm_setters_do(tmp_path, props, start, end):
    """A reversed or too wide caByte range is what its setters leave, in .ui order, and is not warned."""
    node, _ = _lower(tmp_path, _widget("caByte", _str("channel", "W") + props))
    assert (node.qt_props["shift"], node.qt_props["numBits"]) == (start, end - start + 1)
    assert "bigEndian" not in node.qt_props
    assert node.warnings == []


def test_byte_cells_are_outlined(tmp_path):
    """caByte draws each cell in a 1 px black outline (rectangle.cpp:37-38, 86-91)."""
    node = _only(tmp_path, _widget("caByte", _str("channel", "W")))
    assert node["props"]["cellStyle"] == "outlined"
    assert "labelAlignment" not in node["props"]


def test_byte_controller_has_no_cell_style_and_still_warns_a_reversed_range(tmp_path):
    """caByteController is a group of pv-buttons: no cellStyle; its reversed range keeps its warning."""
    props = _str("channel", "W") + _num("startBit", 8) + _num("endBit", 2)
    node, _ = _lower(tmp_path, _widget("caByteController", props))
    assert node.registry_id == "group"
    assert all("caCellStyle" not in cell.qt_props for cell in node.children)
    assert indicators.BIT_ORDER_WARNING.format(widget="w", start=8, end=2) in node.warnings


def test_byte_defaults_are_thirty_two_bits(tmp_path):
    """caByte's constructor sets startBit 0, endBit 31 (cabyte.cpp:41-42); a .ui omits both then."""
    node = _only(tmp_path, _widget("caByte", _str("channel", "W")))
    assert (node["props"]["numBits"], node["props"]["shift"]) == (32, 0)


@pytest.mark.parametrize(
    ("direction", "orientation"),
    [("Up", "vertical"), ("Down", "vertical"), ("Left", "horizontal"), ("Right", "horizontal")],
)
def test_byte_direction_is_orientation(tmp_path, direction, orientation):
    props = _str("channel", "W") + _enum("direction", f"caByte::{direction}")
    assert _only(tmp_path, _widget("caByte", props))["props"]["orientation"] == orientation


def test_byte_colours_and_dropped(tmp_path):
    # The on / off colours are foreground / background (cabyte.h:50-51); caByte has no
    # trueColor / falseColor property.
    props = _str("channel", "W") + _color("foreground", 0, 255, 0) + _color("background", 9, 9, 9) + _num("spacing", 2)
    node, _ = _lower(tmp_path, _widget("caByte", props))
    assert node.qt_props["onColor"] == "#00ff00"
    assert node.qt_props["offColor"] == "#090909"
    assert node.dropped_props == ["spacing"]


def test_byte_without_direction_is_vertical(tmp_path):
    """caQtDM's default direction is Down (cabyte.cpp:54), so vertical (the controller's
    stacked cells: test_byte_controller_cells_write_their_bit)."""
    node = _only(tmp_path, _widget("caByte", _str("channel", "W")))
    assert node["props"]["orientation"] == "vertical"
    assert not any("bit order" in w for w in node.get("warnings", []))


def _byte_cells(props: dict, value: int) -> list[bool]:
    """The cells the viewer's pv-byte-led draws for ``value``, first cell first: cell i shows bit
    shift + i, or shift + numBits-1-i with bigEndian (CarbonWidgets.tsx PVByteIndicator,
    "bigEndian renders the high bit first"; PyDM's PyDMByteIndicator.bigEndian likewise)."""
    bits, shift = props["numBits"], props["shift"]
    order = range(bits - 1, -1, -1) if props.get("bigEndian") else range(bits)
    return [bool((value >> (shift + i)) & 1) for i in order]


@pytest.mark.parametrize(("direction", "orientation"), [("Up", "vertical"), ("Left", "horizontal")])
def test_byte_end_bit_first_direction_is_big_endian(tmp_path, direction, orientation):
    """Up and Left put the end bit in the first cell: bit startBit+i goes to
    cell endBit-startBit-i (cabyte.cpp:103-124). That is pv-byte-led.bigEndian, so it is carried
    and nothing warns. cabyte_2 (MAIN Alarms binary, w-453) is bits 0..2: value 43 = 0b101011
    shows off,on,on as caQtDM does (on,on,off was the mirrored order)."""
    props = _str("channel", "W") + _num("startBit", 0) + _num("endBit", 2) + _enum("direction", f"caByte::{direction}")
    node = _only(tmp_path, _widget("caByte", props))
    assert node["props"]["orientation"] == orientation
    assert node["props"]["bigEndian"] is True
    assert _byte_cells(node["props"], 43) == [False, True, True]
    assert not any("bit order" in w for w in node.get("warnings", []))


def test_byte_big_endian_keeps_the_shifted_range(tmp_path):
    """caByte_21 (MAIN Alarms, w-098) style: bits 4..7 Left; the first cell is bit 7."""
    props = _str("channel", "W") + _num("startBit", 4) + _num("endBit", 7) + _enum("direction", "caByte::Left")
    node = _only(tmp_path, _widget("caByte", props))
    # 0b1001_0000: bit 7 on, 6 off, 5 off, 4 on.
    assert _byte_cells(node["props"], 0x90) == [True, False, False, True]


@pytest.mark.parametrize("direction", ["Down", "Right", None])
def test_byte_start_bit_first_direction_is_not_big_endian(tmp_path, direction):
    """Down / Right (and the Down default, cabyte.cpp:54) put bit startBit in the first cell
    (cabyte.cpp:105-113): no bigEndian."""
    props = _str("channel", "W") + _num("startBit", 0) + _num("endBit", 2)
    if direction:
        props += _enum("direction", f"caByte::{direction}")
    node = _only(tmp_path, _widget("caByte", props))
    assert "bigEndian" not in node["props"]
    assert _byte_cells(node["props"], 43) == [True, True, False]


def _cells(node: dict) -> list[dict]:
    assert node["type"] == "group"
    assert all(cell["type"] == "pv-button" for cell in node["children"])
    return node["children"]


def test_byte_controller_cells_write_their_bit(tmp_path):
    """caByteController writes: each cell is a push button whose click toggles its bit and
    writes the word (Callback_ByteControllerClicked, caqtdm_lib.cpp:8021-8040). Down: cell i is
    bit startBit+i in row i of a gap-less grid (cabytecontroller.cpp:44-46, 103-112)."""
    props = _str("channel", "DEV:WORD") + _num("startBit", 2) + _num("endBit", 5)
    node, ctx = _lower(tmp_path, _widget("caByteController", props))
    assert ctx.writers == {id(ctx.screen.root.children[0]): "DEV:WORD"}
    wire = _only(tmp_path, _widget("caByteController", props))
    cells = _cells(wire)
    assert [c["props"]["bit"] for c in cells] == [2, 3, 4, 5]
    assert [c["props"]["label"] for c in cells] == ["2", "3", "4", "5"]
    for cell in cells:
        p = cell["props"]
        assert (p["pv"], p["readbackPV"], p["buttonType"]) == ("DEV:WORD", "DEV:WORD", "toggle")
        assert "enabled" not in p
    # 40 px high at (10, 10): 4 rows of 10 px, full width (the wire geometry is absolute).
    assert [(c["geometry"]["y"], c["geometry"]["height"], c["geometry"]["width"]) for c in cells] == [
        (10, 10, 100),
        (20, 10, 100),
        (30, 10, 100),
        (40, 10, 100),
    ]
    assert not any("no longer writes" in w for w in wire.get("warnings", []))


def test_byte_controller_default_colours(tmp_path):
    """cabytecontroller.cpp:52-54: true blue, false Qt::gray, text black."""
    cells = _cells(_only(tmp_path, _widget("caByteController", _str("channel", "W") + _num("endBit", 0))))
    p = cells[0]["props"]
    assert (p["onColor"], p["offColor"], p["foregroundColor"]) == ("#0000ff", "#a0a0a4", "#000000")


def test_byte_controller_direction_left_and_colours_are_carried(tmp_path):
    """cabytecontroller_2 (tests.ui L16641): Direction Left, Static on / off colours.
    Left puts the end bit first, labelled endBit-i and writing endBit-startBit-i
    (cabytecontroller.cpp:106-107), in one row."""
    props = (
        _str("channel", "W")
        + _num("startBit", 0)
        + _num("endBit", 3)
        + _enum("direction", "caByteController::Direction::Left")
        + _color("foreground", 253, 0, 0)
        + _color("background", 60, 180, 32)
        + _color("textColor", 1, 2, 3)
    )
    cells = _cells(_only(tmp_path, _widget("caByteController", props)))
    assert [c["props"]["label"] for c in cells] == ["3", "2", "1", "0"]
    assert [c["props"]["bit"] for c in cells] == [3, 2, 1, 0]
    assert [(c["geometry"]["x"], c["geometry"]["width"]) for c in cells] == [(10, 25), (35, 25), (60, 25), (85, 25)]
    p = cells[0]["props"]
    assert (p["onColor"], p["offColor"], p["foregroundColor"]) == ("#fd0000", "#3cb420", "#010203")


def test_byte_controller_alarm_mode_colours_the_set_bits(tmp_path):
    """colorMode Alarm: set bits take the severity colour (setAlarmColors,
    cabytecontroller.cpp:204-231; caqtdm_lib.cpp:5918-5920)."""
    props = (
        _enum("colorMode", "caByteController::Alarm")
        + _str("channel", "DEV:WORD")
        + _num("endBit", 1)
        + _color("foreground", 0, 0, 255)
    )
    body = f'<widget class="caByteController" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    wire = _only(tmp_path, body)
    for cell in _cells(wire):
        (rule,) = cell["rules"]
        assert rule["targetProperty"] == "onColor"
        assert [c["value"] for c in rule["conditions"]] == ["#00cd00", "#ffff00", "#ff0000", "#ffffff"]
        assert rule["default"] == "#0000ff"
    assert not any("colorMode" in w for w in wire.get("warnings", []))


def test_byte_controller_alarm_mode_invalid_is_white(tmp_path):
    """INVALID (severity 3) paints the set bits white, not the static colour
    (setAlarmColors, cabytecontroller.cpp:218-221: INVALID_ALARM / NOTCONNECTED -> AL_WHITE,
    alarmdefs.h:35)."""
    props = _enum("colorMode", "caByteController::Alarm") + _str("channel", "DEV:WORD") + _num("endBit", 0)
    body = f'<widget class="caByteController" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    (cell,) = _cells(_only(tmp_path, body))
    (rule,) = cell["rules"]
    by_expression = {c["expression"]: c["value"] for c in rule["conditions"]}
    assert by_expression["severity({0})==3"] == "#ffffff"


def test_byte_controller_alarm_mode_on_a_local_channel_is_no_alarm_green(tmp_path):
    """A soft or internal channel never carries a severity, so caQtDM shows it
    NO_ALARM (mutexKnobData.cpp:323-343 sets only value and connection; internal_channel.cpp:554-560)
    and setAlarmColors paints the set bits AL_GREEN (cabytecontroller.cpp:204-232). The cells carry
    #00cd00 statically, with no rule and no "has no alarm severity" warning."""
    props = (
        _enum("colorMode", "caByteController::Alarm")
        + _str("channel", "loc://myMask")
        + _num("endBit", 1)
        + _color("foreground", 0, 0, 255)
    )
    body = f'<widget class="caByteController" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    wire = _only(tmp_path, body)
    cells = _cells(wire)
    assert len(cells) == 2
    for cell in cells:
        assert cell["props"]["onColor"] == "#00cd00"
        assert not cell.get("rules")
    assert not any("alarm severity" in w or "colorMode" in w for w in wire.get("warnings", []))


# --------------------------------------------------------------------------
# caThermo / caLinearGauge -> pv-tank
# --------------------------------------------------------------------------
def test_thermo_user_limits_colours_orientation(tmp_path):
    props = (
        _str("channel", "DEV:T")
        + _enum("limitsMode", "caThermo::User")
        + _double("minValue", -5.0)
        + _double("maxValue", 50.0)
        + _enum("direction", "caThermo::Right")
        + _color("foreground", 255, 0, 0)
        + _color("background", 200, 200, 200)
        + _color("textColor", 0, 0, 0)
        + _bool("scaleEnabled", False)
    )
    node = _only(tmp_path, _widget("caThermo", props))
    assert node["type"] == "pv-tank"
    p = node["props"]
    assert p["pv"] == "DEV:T"
    assert (p["minValue"], p["maxValue"], p["limitsFromPV"]) == (-5.0, 50.0, False)
    assert p["orientation"] == "horizontal"
    assert p["fillColor"] == "#ff0000"
    assert p["backgroundColor"] == "#c8c8c8"
    assert p["foregroundColor"] == "#000000"
    assert p["scaleVisible"] is False
    assert "warnings" not in node


@pytest.mark.parametrize("spelling", ["QwtThermoMarker::NoScale", "QwtThermoMarker::ScalePosition::NoScale"])
def test_thermo_no_scale_hides_the_scale(tmp_path, spelling):
    """bpmsingle.ui L26-28; NoScale is QwtThermoMarker's scale-less position
    (qwt_thermo_marker.h:142-150, cathermo.cpp:265)."""
    props = _str("channel", "T") + _enum("scalePosition", spelling)
    node = _only(tmp_path, _widget("caThermo", props))
    assert node["props"]["scaleVisible"] is False
    assert "warnings" not in node


@pytest.mark.parametrize(
    ("position", "direction"),
    [("BottomScale", "Right"), ("QwtThermoMarker::ScalePosition::BottomScale", "Left"), ("RightScale", "Up")],
)
def test_thermo_bottom_or_right_scale_is_drawn_on_the_far_side(tmp_path, position, direction):
    """caThermo_1 (tests.ui, w-348) scalePosition BottomScale: the scale is below the pipe
    (RightScale: right of it), qwt_thermo_marker.h:142-155. The tank draws scaleVisible on the
    near side (top / left) and oppositeScaleVisible on the far side, so the scale moves there."""
    props = _str("channel", "T") + _enum("scalePosition", position) + _enum("direction", f"caThermo::{direction}")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.qt_props["scaleVisible"] is False
    assert node.qt_props["oppositeScaleVisible"] is True
    assert "scalePosition" not in node.dropped_props
    wire = _only(tmp_path, _widget("caThermo", props))
    assert (wire["props"]["scaleVisible"], wire["props"]["oppositeScaleVisible"]) == (False, True)


@pytest.mark.parametrize(
    ("position", "direction", "far"),
    [
        (None, "Right", True),
        (None, "Left", True),
        ("LeftScale", "Right", True),
        ("TopScale", "Right", False),
        (None, "Up", False),
        ("LeftScale", "Down", False),
        ("BottomScale", "Up", False),
        (None, None, False),
    ],
)
def test_thermo_scale_side_follows_qwt_by_orientation(tmp_path, position, direction, far):
    """caThermo_3-6 (MAIN Alarms, Limits) are direction Right with no
    scalePosition. caQtDM keeps qwt's position (cathermo.cpp:246-293), and qwt draws a horizontal
    pipe's scale below it for every position but TopScale, a vertical pipe's left of it for every
    position but RightScale (qwt_thermo_marker.cpp:390-407, 433-450). Below / right is the tank's
    far side (oppositeScaleVisible)."""
    props = _str("channel", "T")
    if position is not None:
        props += _enum("scalePosition", f"QwtThermoMarker::ScalePosition::{position}")
    if direction is not None:
        props += _enum("direction", f"caThermo::{direction}")
    wire = _only(tmp_path, _widget("caThermo", props))
    if far:
        assert (wire["props"]["scaleVisible"], wire["props"]["oppositeScaleVisible"]) == (False, True)
    else:
        assert "oppositeScaleVisible" not in wire["props"]
        assert wire["props"].get("scaleVisible", True) is True
    assert not any("scale" in w for w in wire.get("warnings", []))


def test_byte_default_colours_are_caqtdm_blue_and_gray(tmp_path):
    """cabyte_2 and cabyte (MAIN) set no colours. caByte's constructor sets
    true Qt::blue and false Qt::gray #a0a0a4 (cabyte.cpp:54-55), so the off bits are not the
    viewer's dark default."""
    wire = _only(tmp_path, _widget("caByte", _str("channel", "B")))
    assert (wire["props"]["onColor"], wire["props"]["offColor"]) == ("#0000ff", "#a0a0a4")


def test_byte_explicit_colours_win_over_the_defaults(tmp_path):
    props = _str("channel", "B") + _color("foreground", 0, 255, 0) + _color("background", 255, 0, 0)
    wire = _only(tmp_path, _widget("caByte", props))
    assert (wire["props"]["onColor"], wire["props"]["offColor"]) == ("#00ff00", "#ff0000")


def test_thermo_far_side_scale_stays_hidden_without_a_scale(tmp_path):
    """scaleEnabled false hides the scale wherever it would sit."""
    props = _str("channel", "T") + _enum("scalePosition", "BottomScale") + _bool("scaleEnabled", False)
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.qt_props["scaleVisible"] is False
    assert node.qt_props.get("oppositeScaleVisible", False) is False


def test_thermo_with_a_scale_keeps_the_default(tmp_path):
    props = _str("channel", "T") + _enum("scalePosition", "QwtThermoMarker::ScalePosition::LeftScale")
    node = _only(tmp_path, _widget("caThermo", props))
    assert "scaleVisible" not in node["props"]


@pytest.mark.parametrize(("kind", "fill"), [("Marker", "marker"), ("PipeFromCenter", "center")])
def test_thermo_type_is_the_fill_mode(tmp_path, kind, fill):
    """caThermo type (qwt_thermo_marker.h:128; fillRect, qwt_thermo_marker_61.cpp:1062-1110): Marker
    draws a band at the value, PipeFromCenter fills from the middle of the range."""
    props = _str("channel", "T") + _enum("type", f"QwtThermoMarker::DisplayType::{kind}")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.qt_props["caFillMode"] == fill
    assert node.warnings == [] and "type" not in node.dropped_props
    assert _only(tmp_path, _widget("caThermo", props))["props"]["fillMode"] == fill


def test_thermo_pipe_type_is_consumed(tmp_path):
    props = _str("channel", "T") + _enum("type", "QwtThermoMarker::DisplayType::Pipe")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.warnings == [] and node.dropped_props == []
    assert "caFillMode" not in node.qt_props


def test_thermo_channel_limits_keep_the_ui_range_as_the_fallback(tmp_path):
    """caqtdm_lib.cpp:5741-5755: with equal channel limits caThermo keeps its .ui minValue / maxValue."""
    props = (
        _str("channel", "T")
        + _enum("limitsMode", "caThermo::Channel")
        + _double("minValue", -100.0)
        + _double("maxValue", 900.0)
    )
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.qt_props["limitsFromPV"] is True
    assert (node.qt_props["userMinimum"], node.qt_props["userMaximum"]) == (-100.0, 900.0)
    assert node.dropped_props == []
    p = _only(tmp_path, _widget("caThermo", props))["props"]
    assert (p["limitsFromPV"], p["minValue"], p["maxValue"]) == (True, -100.0, 900.0)


def test_thermo_channel_limits_without_a_ui_range_state_none(tmp_path):
    node, _ = _lower(tmp_path, _widget("caThermo", _str("channel", "T")))
    assert "userMinimum" not in node.qt_props and "userMaximum" not in node.qt_props


def test_linear_gauge_channel_limits_fall_back_to_0_1000(tmp_path):
    """UpdateGauge (caqtdm_lib.cpp:5335-5342): Channel_Limits with equal limits is 0..1000, whatever the .ui says."""
    props = _str("channel", "G") + _double("minValue", 1.0) + _double("maxValue", 5.0)
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.qt_props["limitsFromPV"] is True
    assert (node.qt_props["userMinimum"], node.qt_props["userMaximum"]) == (0.0, 1000.0)
    assert node.dropped_props == ["minValue", "maxValue"]


def test_linear_gauge_user_limits_keep_the_ui_range(tmp_path):
    props = (
        _str("channel", "G")
        + _enum("displayLimits", "caLinearGauge::User_Limits")
        + _double("minValue", 1.0)
        + _double("maxValue", 5.0)
    )
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert (node.qt_props["limitsFromPV"], node.qt_props["userMinimum"], node.qt_props["userMaximum"]) == (
        False,
        1.0,
        5.0,
    )


def test_linear_gauge_scale_font_is_raised_to_the_floor(tmp_path):
    """ND-64: a scale label is never below 8 px; a 5 pt .ui font (7 px) is drawn at 8."""
    font = '<property name="font"><font><family>Arial</family><pointsize>5</pointsize></font></property>'
    node, _ = _lower(tmp_path, _widget("caLinearGauge", _str("channel", "G") + font))
    assert node.qt_props["fontSize"] == 8
    big = '<property name="font"><font><family>Arial</family><pointsize>12</pointsize></font></property>'
    node, _ = _lower(tmp_path, _widget("caLinearGauge", _str("channel", "G") + big))
    assert node.qt_props["fontSize"] == 16


def test_thermo_default_limits_come_from_the_channel(tmp_path):
    node = _only(tmp_path, _widget("caThermo", _str("channel", "T")))
    assert node["props"]["limitsFromPV"] is True


@pytest.mark.parametrize(("direction", "orientation"), [("Down", "vertical"), ("Left", "horizontal")])
def test_thermo_down_or_left_fills_reversed(tmp_path, direction, orientation):
    """caqtdm_lib.cpp:2544-2549: Down / Left swap the limits, so the bar fills from the top / right."""
    props = _str("channel", "T") + _enum("direction", f"caThermo::{direction}")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.warnings == []
    assert "direction" not in node.dropped_props
    wire = _only(tmp_path, _widget("caThermo", props))["props"]
    assert (wire["orientation"], wire["fillReversed"]) == (orientation, True)


@pytest.mark.parametrize("direction", ["Up", "Right"])
def test_thermo_up_or_right_is_not_reversed(tmp_path, direction):
    props = _str("channel", "T") + _enum("direction", f"caThermo::{direction}")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert "caFillReversed" not in node.qt_props


@pytest.mark.parametrize(
    ("look", "direction", "near", "far"),
    [
        ("Outline", "Up", True, None),
        ("Limits", "Right", False, True),
        ("ChannelV", "Down", True, None),
        ("noLabel", "Up", False, None),
        ("noDeco", "Right", False, None),
    ],
)
def test_thermo_look_draws_a_scale_where_scale_position_has_none(tmp_path, look, direction, near, far):
    """cathermo.cpp:209-227, 242-293: Designer sets scalePosition NoScale before look; a scale look then
    puts the scale left of a vertical pipe and below a horizontal one (the tank's far side)."""
    props = (
        _str("channel", "T")
        + _enum("scalePosition", "QwtThermoMarker::ScalePosition::NoScale")
        + _enum("direction", f"caThermo::{direction}")
        + _enum("look", f"caThermo::{look}")
    )
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert node.qt_props.get("scaleVisible", True) is near
    assert node.qt_props.get("oppositeScaleVisible") is far
    assert "look" not in node.dropped_props


def test_thermo_look_leaves_a_stated_scale_position(tmp_path):
    props = _str("channel", "T") + _enum("scalePosition", "LeftScale") + _enum("look", "caThermo::noLabel")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert "scaleVisible" not in node.qt_props
    assert node.dropped_props == []


@pytest.mark.parametrize("mode", ["Alarm", "Alarm_Default", "Alarm_Static"])
def test_thermo_alarm_mode_is_alarm_sensitive(tmp_path, mode):
    """cathermo.h:99: the alarm modes fill the bar with the channel's severity colour."""
    props = _enum("colorMode", f"caThermo::{mode}") + _str("channel", "T")
    body = f'<widget class="caThermo" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    node = _only(tmp_path, body)
    assert node["props"]["alarmSensitive"] is True
    assert not node.get("rules")


def test_thermo_alarm_with_user_limits_keeps_the_value_rule(tmp_path):
    """With user limits caQtDM's alarm is the value outside minValue..maxValue, not the severity."""
    props = (
        _enum("colorMode", "caThermo::Alarm")
        + _str("channel", "T")
        + _enum("limitsMode", "caThermo::User")
        + _double("minValue", 0.0)
        + _double("maxValue", 5.0)
    )
    body = f'<widget class="caThermo" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    node = _only(tmp_path, body)
    assert "alarmSensitive" not in node["props"]
    assert [rule["targetProperty"] for rule in node["rules"]] == ["fillColor"]


@pytest.mark.parametrize("mode", ["Static", "Default"])
def test_thermo_static_modes_are_not_alarm_sensitive(tmp_path, mode):
    props = _enum("colorMode", f"caThermo::{mode}") + _str("channel", "T")
    body = f'<widget class="caThermo" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    assert "alarmSensitive" not in _only(tmp_path, body)["props"]
    assert "zones" not in _only(tmp_path, body)["props"]


@pytest.mark.parametrize(
    ("fmt", "mode", "precision", "expected"),
    [
        (None, None, None, {"caFormat": "decimal"}),
        ("decimal", "User", 3, {"caFormat": "decimal", "caPrecision": 3, "caPrecisionFromPV": False}),
        (
            "decimal",
            "User",
            -2,
            {"caFormat": "exponential", "caPrecision": 2, "caPrecisionFromPV": False, "caExponentForm": "printf"},
        ),
        ("exponential", None, 4, {"caFormat": "exponential", "caExponentForm": "printf"}),
        ("engr_notation", None, None, {"caFormat": "exponential", "caExponentForm": "printf"}),
        (
            "compact",
            "User",
            2,
            {"caFormat": "compact", "caPrecision": 2, "caPrecisionFromPV": False, "caExponentForm": "printf"},
        ),
        ("truncated", "User", 2, {"caFormatTemplate": "%d"}),
        ("decimal", "User", 40, {"caFormat": "decimal", "caPrecision": 17, "caPrecisionFromPV": False}),
    ],
)
def test_thermo_number_format_is_the_scale_label_format(tmp_path, fmt, mode, precision, expected):
    """cathermo.cpp:525-553: formatType, precision (default 1) and precisionMode (default Channel);
    engr_notation prints "%.Nle" as exponential does, truncated "%d" of the value cast to int."""
    props = _str("channel", "T")
    if fmt is not None:
        props += _enum("formatType", f"caThermo::{fmt}")
    if mode is not None:
        props += _enum("precisionMode", f"caThermo::{mode}")
    if precision is not None:
        props += _num("precision", precision)
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    keys = ("caFormat", "caPrecision", "caPrecisionFromPV", "caFormatTemplate", "caExponentForm")
    assert {key: node.qt_props[key] for key in keys if key in node.qt_props} == expected
    assert not {"formatType", "precision", "precisionMode"} & set(node.dropped_props)
    _only(tmp_path, _widget("caThermo", props))


def test_thermo_user_precision_defaults_to_one(tmp_path):
    props = _str("channel", "T") + _enum("precisionMode", "caThermo::User")
    node, _ = _lower(tmp_path, _widget("caThermo", props))
    assert (node.qt_props["caPrecision"], node.qt_props["caPrecisionFromPV"]) == (1, False)


def test_linear_gauge_limits_and_orientation(tmp_path):
    props = (
        _str("channel", "G")
        + _enum("displayLimits", "caLinearGauge::User_Limits")
        + _double("minValue", 0.0)
        + _double("maxValue", 10.0)
        + _enum("orientation", "Qt::Horizontal")
        + _double("highError", 9.0)
    )
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.registry_id == "pv-tank"
    assert node.qt_props["userMinimum"] == 0.0
    assert node.qt_props["userMaximum"] == 10.0
    assert node.qt_props["limitsFromPV"] is False
    assert node.qt_props["orientation"] == "horizontal"
    assert node.dropped_props == ["highError"]


@pytest.mark.parametrize(
    ("mode", "zones"), [(None, "bands"), ("COLORBAR", "bands"), ("GRADIENT", "blend"), ("SINGLECOLOR", "value")]
)
def test_linear_gauge_colour_mode_is_the_zones(tmp_path, mode, zones):
    """egauge's colorMode (default COLORBAR, egauge.cpp:46) colours the bar by the alarm limits in
    every mode (egauge.cpp:236-330), in green, orange (243,186,7) and red (egauge.cpp:41, 49)."""
    colour = _enum("colorMode", f"EAbstractGauge::ColorMode::{mode}") if mode else ""
    body = f'<widget class="caLinearGauge" name="g">{_geom(0, 0, 50, 100)}{_str("channel", "G")}{colour}</widget>'
    node, _ = _lower(tmp_path, body)
    assert node.warnings == []
    assert "colorMode" not in node.dropped_props
    p = _only(tmp_path, body)["props"]
    assert (p["zones"], p["zoneLimitsFrom"]) == (zones, "channel")
    assert (p["normalZoneColor"], p["warningZoneColor"], p["alarmZoneColor"]) == ("#00ff00", "#f3ba07", "#ff0000")


# --------------------------------------------------------------------------
# caCircularGauge / caMeter -> pv-meter
# --------------------------------------------------------------------------
def test_meter_user_limits(tmp_path):
    props = (
        _str("channel", "DEV:P")
        + _enum("limitsMode", "caMeter::User")
        + _double("minValue", 1.0)
        + _double("maxValue", 3.0)
        + _bool("valueDisplayed", True)
    )
    node = _only(tmp_path, _widget("caMeter", props))
    assert node["type"] == "pv-meter"
    assert node["props"]["pv"] == "DEV:P"
    assert (node["props"]["min"], node["props"]["max"]) == (1.0, 3.0)
    assert node["props"]["showValue"] is True


def test_thermo_default_colours_are_a_black_bar(tmp_path):
    """caThermo's constructor (cathermo.cpp:92-94) sets background (224,224,224),
    foreground and textColor black; the pipe is background.darker(125) (cathermo.cpp:144-146):
    a black bar in a (179,179,179) pipe, not the viewer's blue."""
    node = _only(tmp_path, _widget("caThermo", _str("channel", "T")))
    p = node["props"]
    assert (p["fillColor"], p["emptyColor"], p["backgroundColor"], p["foregroundColor"]) == (
        "#000000",
        "#b3b3b3",
        "#e0e0e0",
        "#000000",
    )


def test_thermo_default_colour_mode_ignores_the_ui_foreground(tmp_path):
    """colorMode Default paints the bar darkRed and the pipe lightGray.darker(125)
    (cathermo.cpp:86-87, 132-143), whatever the .ui foreground says."""
    props = _enum("colorMode", "caThermo::Default") + _str("channel", "T") + _color("foreground", 253, 0, 0)
    body = f'<widget class="caThermo" name="w">{_geom(10, 10, 100, 40)}{props}</widget>'
    p = _only(tmp_path, body)["props"]
    assert (p["fillColor"], p["emptyColor"]) == ("#800000", "#9a9a9a")


def test_linear_gauge_reference_fill_and_value_format(tmp_path):
    """calineargauge_6 (tests.ui L5425): fillMode FROM_REF, reference 300, valueFormat %.0f. The
    fill starts at the reference, the marker is drawn there, and the format is the gaugeFormat."""
    props = (
        _str("channel", "G")
        + _enum("fillMode", "caLinearGauge::FillMode::FROM_REF")
        + _double("reference", 300.0)
        + _bool("referenceEnabled", True)
        + _enum("colorMode", "EAbstractGauge::ColorMode::GRADIENT")
        + _str("valueFormat", "%.0f")
    )
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.warnings == []
    assert not {"reference", "referenceEnabled", "valueFormat"} & set(node.dropped_props)
    p = _only(tmp_path, _widget("caLinearGauge", props))["props"]
    assert (p["fillMode"], p["reference"], p["showReferenceMarker"]) == ("reference", 300.0, True)
    assert (p["zones"], p["gaugeFormat"]) == ("blend", "%.0f")
    assert not {"formatTemplate", "exponentForm"} & set(p)


@pytest.mark.parametrize(("fill", "mode"), [("ALL", "whole"), ("FROM_MIN", "minimum"), ("FROM_ZERO", "zero")])
def test_linear_gauge_fill_mode(tmp_path, fill, mode):
    props = _str("channel", "G") + _enum("fillMode", f"caLinearGauge::{fill}")
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.qt_props["caFillMode"] == mode
    # The reference marker is drawn whatever the fill (egauge.cpp:45-58), so the reference is stated too.
    assert (node.qt_props["caReference"], node.qt_props["caShowReferenceMarker"]) == (3, True)
    assert node.warnings == []


@pytest.mark.parametrize("cls", ["caLinearGauge", "caCircularGauge"])
def test_gauge_reference_defaults_to_three_with_its_marker(tmp_path, cls):
    """EAbstractGauge's constructor: referenceEnabled true, reference 3 (egauge.cpp:45-58)."""
    node, _ = _lower(tmp_path, _widget(cls, _str("channel", "G")))
    assert (node.qt_props["caReference"], node.qt_props["caShowReferenceMarker"]) == (3, True)


@pytest.mark.parametrize("cls", ["caLinearGauge", "caCircularGauge"])
def test_gauge_reference_marker_off_and_its_value(tmp_path, cls):
    props = _str("channel", "G") + _bool("referenceEnabled", False) + _double("reference", -2.5)
    node, _ = _lower(tmp_path, _widget(cls, props))
    assert (node.qt_props["caReference"], node.qt_props["caShowReferenceMarker"]) == (-2.5, False)
    assert node.warnings == []
    assert not {"reference", "referenceEnabled"} & set(node.dropped_props)
    p = _only(tmp_path, _widget(cls, props))["props"]
    assert (p["reference"], p["showReferenceMarker"]) == (-2.5, False)


@pytest.mark.parametrize(
    ("cls", "ticks", "divisions"),
    [
        # egauge.h:41-43: 6 linear and 11 circular majors, 5 minor steps, when the .ui is silent.
        ("caLinearGauge", "", (5, 5)),
        ("caCircularGauge", "", (10, 5)),
        ("caLinearGauge", _num("numMajorTicks", 3) + _num("numMinorTicks", 2), (2, 2)),
        ("caCircularGauge", _num("numMajorTicks", 6) + _num("numMinorTicks", 10), (5, 10)),
        # egauge.cpp:218-228 does not clamp; the fields take at least one step.
        ("caLinearGauge", _num("numMajorTicks", 1) + _num("numMinorTicks", 0), (1, 1)),
        ("caCircularGauge", _num("numMajorTicks", -4) + _num("numMinorTicks", -1), (1, 1)),
    ],
)
def test_gauge_ticks_are_scale_divisions(tmp_path, cls, ticks, divisions):
    node, _ = _lower(tmp_path, _widget(cls, _str("channel", "G") + ticks))
    assert (node.qt_props["caScaleDivisions"], node.qt_props["caScaleMinorDivisions"]) == divisions
    assert not {"numMajorTicks", "numMinorTicks"} & set(node.dropped_props)
    p = _only(tmp_path, _widget(cls, _str("channel", "G") + ticks))["props"]
    assert (p["scaleDivisions"], p["scaleMinorDivisions"]) == divisions


@pytest.mark.parametrize("cls", ["caThermo", "caMeter"])
def test_thermo_and_meter_have_no_ticks_reference_or_gauge_format(tmp_path, cls):
    node, _ = _lower(tmp_path, _widget(cls, _str("channel", "G")))
    keys = {"caScaleDivisions", "caScaleMinorDivisions", "caShowReferenceMarker", "caReference", "caGaugeFormat"}
    assert not keys & set(node.qt_props)
    assert "caBarOutlineColor" not in node.qt_props


def test_linear_gauge_bar_has_a_black_outline(tmp_path):
    """cagauge.cpp:171-198: the bar's 1 px outline is black in every colorMode."""
    for mode in ("COLORBAR", "GRADIENT", "SINGLECOLOR"):
        props = _str("channel", "G") + _enum("colorMode", f"EAbstractGauge::{mode}")
        node = _only(tmp_path, _widget("caLinearGauge", props))
        assert node["props"]["barOutlineColor"] == "#000000"


@pytest.mark.parametrize(("cls", "fill"), [("caMeter", "circle"), ("caCircularGauge", "circle")])
def test_dial_face_fill(tmp_path, cls, fill):
    """caMeter fills the whole dial circle (cameter.cpp:312-326); caCircularGauge draws its full inner circle in the
    window colour over the colour bar (drawColorBar, cagauge.cpp:542), not a swept sector."""
    node = _only(tmp_path, _widget(cls, _str("channel", "G")))
    assert node["props"]["faceFill"] == fill


def test_gauge_user_alarm_limits_are_stated_zone_limits(tmp_path):
    """alarmLimits User_Alarms keeps the .ui's limits (caqtdm_lib.cpp:5366-5393), -10/-5/5/10 unset."""
    props = (
        _str("channel", "G")
        + _enum("alarmLimits", "EAbstractGauge::User_Alarms")
        + _double("lowError", 1.0)
        + _double("highWarning", 7.5)
    )
    for cls in ("caLinearGauge", "caCircularGauge"):
        node, _ = _lower(tmp_path, _widget(cls, props))
        assert node.qt_props["caZoneLimitsFrom"] == "stated"
        assert node.qt_props["caZoneLimits"] == {"lowAlarm": 1.0, "lowWarning": -5, "highWarning": 7.5, "highAlarm": 10}
        assert not {"alarmLimits", "lowError", "highWarning"} & set(node.dropped_props)
        _only(tmp_path, _widget(cls, props))


def test_gauge_no_alarm_limits_is_all_normal(tmp_path):
    props = _str("channel", "G") + _enum("alarmLimits", "EAbstractGauge::None") + _double("lowError", 1.0)
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.qt_props["caZoneLimitsFrom"] == "none"
    assert "caZoneLimits" not in node.qt_props
    assert node.dropped_props == ["lowError"]


def test_linear_gauge_default_fill_mode_is_whole(tmp_path):
    # cagauge.cpp:51: the default fill mode is ALL, a marker over a full bar.
    node, _ = _lower(tmp_path, _widget("caLinearGauge", _str("channel", "G")))
    assert node.qt_props["caFillMode"] == "whole"
    assert node.qt_props["caGaugeFormat"] == "%.1f"
    assert node.warnings == []


def test_linear_gauge_from_min_fill_is_silent(tmp_path):
    props = (
        _str("channel", "G")
        + _enum("fillMode", "caLinearGauge::FROM_MIN")
        + _enum("colorMode", "EAbstractGauge::SINGLECOLOR")
    )
    node, _ = _lower(tmp_path, _widget("caLinearGauge", props))
    assert node.warnings == []
    assert (node.qt_props["caFillMode"], node.qt_props["caZones"]) == ("minimum", "value")


def test_circular_gauge_value_format_and_colour_bar(tmp_path):
    """cacirculargauge (tests.ui L5582): valueFormat %.0f, colorMode COLORBAR."""
    props = _str("channel", "G") + _str("valueFormat", "%.0f") + _enum("colorMode", "EAbstractGauge::COLORBAR")
    node = _only(tmp_path, _widget("caCircularGauge", props))
    assert "warnings" not in node
    p = node["props"]
    assert (p["gaugeFormat"], p["zones"], p["zoneLimitsFrom"]) == ("%.0f", "bands", "channel")
    assert (p["sweepAngle"], p["scaleVisible"]) == (300, True)


@pytest.mark.parametrize(
    "fmt",
    # One double conversion, caQtDM's eng templates and text with no conversion are all kept as written.
    ["%.2e", "%g", "%8.3E", "%.2eng", "%6.1eng", "%.3feng", "no conversion", "abc", "%.1f %%", "%lf V"],
)
@pytest.mark.parametrize("cls", ["caLinearGauge", "caCircularGauge"])
def test_gauge_value_format_is_the_gauge_format(tmp_path, cls, fmt):
    node, _ = _lower(tmp_path, _widget(cls, _str("channel", "G") + _str("valueFormat", fmt)))
    assert node.qt_props["caGaugeFormat"] == fmt
    assert not {"caFormatTemplate", "caExponentForm", "caFormat"} & set(node.qt_props)
    assert node.warnings == []
    assert "valueFormat" not in node.dropped_props
    assert _only(tmp_path, _widget(cls, _str("channel", "G") + _str("valueFormat", fmt)))["props"]["gaugeFormat"] == fmt


@pytest.mark.parametrize("fmt", ["%f %f", "%.1f to %.2e", "%d", "%s", "%5.2x", "50%"])
def test_gauge_value_format_with_no_defined_output_warns(tmp_path, fmt):
    """More than one conversion, or one that is not a double's, is undefined behaviour in caQtDM's asprintf: it
    is not emitted and warns, saying so."""
    node, _ = _lower(tmp_path, _widget("caLinearGauge", _str("channel", "G") + _str("valueFormat", fmt)))
    assert "caGaugeFormat" not in node.qt_props
    assert node.warnings == [
        indicators.UNCARRIED_WARNING.format(
            widget="w", prop="valueFormat", value=repr(fmt), effect=indicators.UNDEFINED_FORMAT_EFFECT
        )
    ]
    assert "caQtDM's own output is undefined" in node.warnings[0]
    assert "valueFormat" in node.dropped_props


def test_gauge_empty_value_format_warns(tmp_path):
    """An empty template prints QString::setNum(value) (eng_notation.cpp:119-129), which no field states."""
    node, _ = _lower(tmp_path, _widget("caCircularGauge", _str("channel", "G") + _str("valueFormat", "")))
    assert "caGaugeFormat" not in node.qt_props
    assert node.warnings == ["w: valueFormat '' is not carried; the value shows in the target's default format"]


def test_meter_user_precision_is_carried_and_base_colour_is_left_to_the_colours_step(tmp_path):
    """cameter (tests.ui L13245): precision 0 User, Static baseColor. The colours step states the
    dial colours baseColor gives, so the lowerer does not warn it."""
    props = (
        _str("channel", "M")
        + _enum("precisionMode", "caMeter::User")
        + _num("precision", 0)
        + _color("baseColor", 170, 255, 255)
    )
    node, _ = _lower(tmp_path, _widget("caMeter", props))
    assert node.warnings == []
    assert (node.qt_props["caFormat"], node.qt_props["caPrecision"], node.qt_props["caPrecisionFromPV"]) == (
        "decimal",
        0,
        False,
    )


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("exponential", {"caFormat": "exponential", "caExponentForm": "printf"}),
        ("engr_notation", {"caFormat": "exponential", "caExponentForm": "printf"}),
        ("compact", {"caFormat": "compact", "caExponentForm": "printf"}),
        ("truncated", {"caFormatTemplate": "%d"}),
    ],
)
def test_meter_format_type(tmp_path, fmt, expected):
    """cameter.cpp:209-234: engr_notation prints "%.Nle" as exponential does; truncated "%d"."""
    node, _ = _lower(tmp_path, _widget("caMeter", _str("channel", "M") + _enum("formatType", f"caMeter::{fmt}")))
    keys = ("caFormat", "caExponentForm", "caFormatTemplate", "caPrecision")
    assert {key: node.qt_props[key] for key in keys if key in node.qt_props} == expected
    assert node.dropped_props == []


@pytest.mark.parametrize(("cls", "sweep"), [("caMeter", 270), ("caCircularGauge", 300)])
def test_dial_sweep_and_scale(tmp_path, cls, sweep):
    """cameter.cpp:104 setScaleArc(0, 270); cagauge.cpp:426 m_arcLength 300; the scale is drawn by
    default (cameter.cpp:136, egauge.cpp:47) and scaleEnabled false hides it."""
    p = _only(tmp_path, _widget(cls, _str("channel", "M")))["props"]
    assert (p["sweepAngle"], p["scaleVisible"]) == (sweep, True)
    node, _ = _lower(tmp_path, _widget(cls, _str("channel", "M") + _bool("scaleEnabled", False)))
    assert node.qt_props["caScaleVisible"] is False
    assert "scaleEnabled" not in node.dropped_props


@pytest.mark.parametrize("cls", ["caMeter", "caCircularGauge"])
def test_dial_channel_limits_fall_back_to_0_1000(tmp_path, cls):
    """UpdateMeter (caqtdm_lib.cpp:5406-5411) and UpdateGauge (5335-5342): channel limits when they differ, else
    0..1000, whatever the .ui says."""
    props = _str("channel", "P") + _double("minValue", 1.0)
    node, _ = _lower(tmp_path, _widget(cls, props))
    assert node.dropped_props == ["minValue"]
    p = _only(tmp_path, _widget(cls, props))["props"]
    assert (p["limitsFromPV"], p["min"], p["max"]) == (True, 0.0, 1000.0)


def test_dial_user_limits_state_no_limits_from_pv(tmp_path):
    props = (
        _str("channel", "P")
        + _enum("limitsMode", "caMeter::User")
        + _double("minValue", 1.0)
        + _double("maxValue", 5.0)
    )
    p = _only(tmp_path, _widget("caMeter", props))["props"]
    assert (p["min"], p["max"]) == (1.0, 5.0)
    assert "limitsFromPV" not in p


@pytest.mark.parametrize(("stated", "style"), [(True, "linear"), (False, None), (None, None)])
def test_led_linear_gradient_is_gradient_style(tmp_path, stated, style):
    """eled.cpp:42, 104-131: linearGradient shades along the diagonal; radial (the spec default) otherwise."""
    props = _str("channel", "L") + ("" if stated is None else _bool("linearGradient", stated))
    node, _ = _lower(tmp_path, _widget("caLed", props))
    assert "linearGradient" not in node.dropped_props
    assert _only(tmp_path, _widget("caLed", props))["props"].get("gradientStyle") == style


def test_circular_gauge_display_limits_and_label(tmp_path):
    props = (
        _str("channel", "G")
        + _enum("displayLimits", "caCircularGauge::User_Limits")
        + _double("minValue", -1.0)
        + _double("maxValue", 1.0)
        + _str("label", "$(P) gauge")
    )
    node, _ = _lower(tmp_path, _widget("caCircularGauge", props))
    assert node.registry_id == "pv-meter"
    assert (node.qt_props["userMinimum"], node.qt_props["userMaximum"]) == (-1.0, 1.0)
    assert node.qt_props["text"] == "${P} gauge"
    assert node.dropped_props == []


def test_macro_channel_is_normalised(tmp_path):
    node = _only(tmp_path, _widget("caMeter", _str("channel", "$(DEV):P")))
    assert node["props"]["pv"] == "${DEV}:P"


# --------------------------------------------------------------------------
# Scale labels: size and colour as caQtDM draws them
# --------------------------------------------------------------------------
def _sized(cls: str, props: str, w: int, h: int) -> str:
    mode = _enum("colorMode", f"{cls}::Static") if cls in indicators._COLOUR_STEP_CLASSES else ""
    return f'<widget class="{cls}" name="w">{_geom(10, 10, w, h)}{mode}{props}</widget>'


@pytest.mark.parametrize(("w", "h", "px"), [(250, 200, 13), (400, 300, 21), (95, 80, 8)])
def test_meter_scale_labels_are_a_25th_of_the_width(tmp_path, w, h, px):
    """caMeter::resizeEvent sets the font to width/25 pt (cameter.cpp:329-337): 250 px is 10 pt, 13 px.
    95 px gives 3.8 pt, 5 px, which the readable floor (8 px) raises."""
    node = _only(tmp_path, _sized("caMeter", _str("channel", "M"), w, h))
    assert node["props"]["fontSize"] == px


@pytest.mark.parametrize(("w", "h", "px"), [(300, 200, 14), (110, 110, 8)])
def test_circular_gauge_scale_labels_scale_with_the_dial(tmp_path, w, h, px):
    """caCircularGauge draws its labels at 5.4 pt in a 100-unit window on the smaller side
    (cagauge.cpp:446-450, 649-655): 200 px is 10.8 pt, 14 px; 110 px is 7.9 px, floored to 8."""
    node = _only(tmp_path, _sized("caCircularGauge", _str("channel", "G"), w, h))
    assert node["props"]["fontSize"] == px


def test_thermo_scale_labels_fit_the_room_beside_the_pipe(tmp_path):
    """caThermo fits the longest label to the room beside the pipe: width*3/5 - 15 when vertical
    (cathermo.cpp:431-450). 0..100 at one decimal: "100.0", 2.5 em, in 105 px is 42 px, past the
    20 pt (27 px) cap."""
    props = _str("channel", "T") + _enum("limitsMode", "caThermo::User") + _double("maxValue", 100)
    props += _enum("precisionMode", "caThermo::User") + _num("precision", 1)
    node = _only(tmp_path, _sized("caThermo", props, 200, 300))
    assert node["props"]["fontSize"] == 27


def test_narrow_thermo_scale_labels_take_the_readable_floor(tmp_path):
    """A horizontal 150x30 caThermo has 30*3/5 - 10 = 8 px for its labels (cathermo.cpp:456-475), so
    caQtDM draws them at its 3 pt minimum; the readable floor makes that 8 px."""
    props = _str("channel", "T") + _enum("direction", "caThermo::Right") + _enum("formatType", "caThermo::exponential")
    node = _only(tmp_path, _sized("caThermo", props, 150, 30))
    assert node["props"]["fontSize"] == 8


@pytest.mark.parametrize("cls", ["caLinearGauge", "caCircularGauge"])
def test_gauge_scale_and_labels_are_black(tmp_path, cls):
    """Both gauges draw the scale, its labels and the value with a fixed black pen (cagauge.cpp:183-215,
    584-586, 639-661); the .ui has no colour for them."""
    node = _only(tmp_path, _widget(cls, _str("channel", "G")))
    assert node["props"]["foregroundColor"] == "#000000"


def test_circular_gauge_face_is_the_window_colour(tmp_path):
    """drawColorBar fills the inner circle with palette().window() (cagauge.cpp:543-548), under the labels."""
    node = _only(tmp_path, _widget("caCircularGauge", _str("channel", "G")))
    assert node["props"]["faceColor"] == "#efefef"


# --------------------------------------------------------------------------
# caThermo scaleValueEnabled / decayOption / decayTime, caCircularGauge externalScale
# --------------------------------------------------------------------------
@pytest.mark.parametrize("stated", [True, False])
def test_thermo_stated_scale_value_is_show_value(tmp_path, stated):
    """cathermo.cpp:488-500: scaleValueEnabled paints the value on the liquid; a stated value is emitted."""
    node, _ = _lower(tmp_path, _widget("caThermo", _str("channel", "T") + _bool("scaleValueEnabled", stated)))
    assert node.qt_props["caShowValue"] is stated
    assert "scaleValueEnabled" not in node.dropped_props
    assert (
        _only(tmp_path, _widget("caThermo", _str("channel", "T") + _bool("scaleValueEnabled", stated)))["props"][
            "showValue"
        ]
        is stated
    )


def test_thermo_silent_scale_value_emits_nothing(tmp_path):
    """caQtDM's default is false (cathermo.cpp:111), which is what an absent showValue draws."""
    props = _only(tmp_path, _widget("caThermo", _str("channel", "T")))["props"]
    assert "showValue" not in props


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ("", 1.0),  # qwt_thermo_marker_61.cpp:172: decayTime 1.0 when the .ui is silent
        (_double("decayTime", 0.5), 0.5),
        (_enum("direction", "caThermo::Up") + _enum("type", "caThermo::Pipe"), 1.0),
        (_enum("direction", "caThermo::Down"), 1.0),
    ],
)
def test_thermo_decay_on_a_vertical_pipe_is_peak_decay_time(tmp_path, extra, expected):
    """qwt_thermo_marker_61.cpp:260, 655, 698: the peak line is drawn on a vertical Pipe only."""
    body = _widget("caThermo", _str("channel", "T") + _bool("decayOption", True) + extra)
    node, _ = _lower(tmp_path, body)
    assert node.qt_props["caPeakDecayTime"] == expected
    assert not {"decayOption", "decayTime"} & set(node.dropped_props)
    assert node.warnings == []
    assert _only(tmp_path, body)["props"]["peakDecayTime"] == expected


@pytest.mark.parametrize(
    "extra",
    [
        _enum("direction", "caThermo::Right"),
        _enum("direction", "caThermo::Left"),
        _enum("type", "caThermo::Marker"),
        _enum("type", "caThermo::PipeFromCenter"),
    ],
)
def test_thermo_decay_where_caqtdm_draws_no_line_emits_nothing(tmp_path, extra):
    """A horizontal, Marker or PipeFromCenter caThermo draws no peak line in caQtDM: by design, no field, no
    warning, and the properties are not dropped."""
    body = _widget("caThermo", _str("channel", "T") + _bool("decayOption", True) + _double("decayTime", 0.5) + extra)
    node, _ = _lower(tmp_path, body)
    assert "caPeakDecayTime" not in node.qt_props
    assert not {"decayOption", "decayTime"} & set(node.dropped_props)
    assert node.warnings == []


@pytest.mark.parametrize("extra", ["", _bool("decayOption", False) + _double("decayTime", 0.5)])
def test_thermo_without_decay_option_emits_no_peak(tmp_path, extra):
    node, _ = _lower(tmp_path, _widget("caThermo", _str("channel", "T") + extra))
    assert "caPeakDecayTime" not in node.qt_props
    assert not {"decayOption", "decayTime"} & set(node.dropped_props)
    assert node.warnings == []


@pytest.mark.parametrize("value", [0.0, -1.5])
def test_thermo_decay_time_not_above_zero_is_warned_by_name(tmp_path, value):
    """caQtDM divides by decayTime (qwt_thermo_marker_61.cpp:659); the spec takes only a time above 0."""
    body = _widget("caThermo", _str("channel", "T") + _bool("decayOption", True) + _double("decayTime", value))
    node, _ = _lower(tmp_path, body)
    assert "caPeakDecayTime" not in node.qt_props
    shown = int(value) if value.is_integer() else value
    assert node.warnings == [
        indicators.UNCARRIED_WARNING.format(
            widget="w", prop="decayTime", value=shown, effect=indicators.DECAY_TIME_EFFECT
        )
    ]
    assert "peakDecayTime" not in _only(tmp_path, body)["props"]


@pytest.mark.parametrize(("stated", "placement"), [(True, "outside"), (False, "inside")])
def test_circular_gauge_external_scale_is_scale_placement(tmp_path, stated, placement):
    """cagauge.cpp:446-455, 592-596, 645-648: externalScale moves the ticks and labels outside a smaller ring."""
    body = _widget("caCircularGauge", _str("channel", "G") + _bool("externalScale", stated))
    node, _ = _lower(tmp_path, body)
    assert node.qt_props["caScalePlacement"] == placement
    assert "externalScale" not in node.dropped_props
    assert _only(tmp_path, body)["props"]["scalePlacement"] == placement


def test_circular_gauge_silent_external_scale_is_inside(tmp_path):
    """externalScale is false unless stated (cagauge.cpp:430); the placement is always stated, as the viewer keys
    caQtDM's ring and label radii on it (cagauge.cpp:446-480)."""
    assert _only(tmp_path, _widget("caCircularGauge", _str("channel", "G")))["props"]["scalePlacement"] == "inside"


def test_meter_states_no_scale_placement(tmp_path):
    assert "scalePlacement" not in _only(tmp_path, _widget("caMeter", _str("channel", "G")))["props"]


@pytest.mark.parametrize(("stated", "points"), [(True, 5.5), (False, 5.4), (None, 5.4)])
def test_circular_gauge_font_estimate_follows_the_emitted_placement(tmp_path, stated, points):
    """The label font estimate (cagauge.cpp:645-655) reads the same placement the node carries."""
    extra = "" if stated is None else _bool("externalScale", stated)
    node, _ = _lower(tmp_path, _widget("caCircularGauge", _str("channel", "G") + extra))
    assert node.qt_props["fontSize"] == indicators._px(points * 40 / 100)


@pytest.mark.parametrize("stated", [True, False])
def test_linear_gauge_external_scale_has_no_effect(tmp_path, stated):
    """Only caCircularGauge reads externalScale (cagauge.cpp:448, 592, 645): by design, nothing is emitted."""
    body = _widget("caLinearGauge", _str("channel", "G") + _bool("externalScale", stated))
    node, _ = _lower(tmp_path, body)
    assert "caScalePlacement" not in node.qt_props
    assert "externalScale" not in node.dropped_props
    assert node.warnings == []
