"""Tests for the caQtDM write-button lowerers (:mod:`pydmconverter.caqtdm.widgets.buttons`).

Rules (caQtDM source at commit bf3df34):

- caMessageButton writes pressMessage on press and releaseMessage on release; an empty message writes
  nothing on that edge (lib:7982-8017). Each message is stated as written (the
  viewer reads it at the write by the channel's kind); an empty press message states ``writesOnPress``
  false.
- A non-zero disableChannel disables the button: an ``enabled`` rule, enabled while the channel is 0.
- caToggleButton writes trueValue / falseValue: a pv-checkbox with onValue / offValue.
- caQtDM has no confirmation dialog, so none is added.
- Every writer is recorded in ``ctx.writers``; a writer whose own Qt ``enabled`` is false is read-only.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pydmconverter.caqtdm.fonts import fitted_font_px
from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaScreen, CaWidget
from pydmconverter.caqtdm.widgets import buttons
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, color as _color, enum as _enum, geom as _geom, string as _str


def _ui(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n'
    )


def _widget(cls: str, props: str, geom: str = _geom(10, 10, 100, 24), name: str = "w") -> str:
    return f'<widget class="{cls}" name="{name}">{geom}{props}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(_ui(body), encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _child(tmp_path: Path, body: str) -> dict:
    (child,) = _convert(tmp_path, body)["root"]["children"]
    return child


def _message(tmp_path: Path, props: str) -> dict:
    return _child(tmp_path, _widget("caMessageButton", _str("channel", "X:CMD") + props))


def _lower(cls: str, props: dict, geometry=(0, 0, 100, 24)):
    widget = CaWidget(cls=cls, name="w", props=props, geometry=geometry, in_layout=False, element=ET.Element("widget"))
    ctx = Context(screen=CaScreen(root=widget, connections=[]))
    return buttons.LOWERERS[cls](widget, ctx), ctx, widget


# --- caMessageButton: values per edge --------------------------------------------


@pytest.mark.parametrize(
    ("press", "release"),
    [("1", "0"), ("-3", "+7"), ("2.5", "1e3"), ("0x1F", "0XA"), ("OPEN", "CLOSE"), ("1_000", "nan"), ("1 2", "0x")],
)
@pytest.mark.requirement(7)
@pytest.mark.writes("caMessageButton")
def test_message_texts_are_stated_as_written(tmp_path, press, release):
    """The viewer reads each message at the write by the channel's kind (a string channel gets it
    verbatim), so the converter states the text as written, never a number of its own reading."""
    node = _message(tmp_path, _str("pressMessage", press) + _str("releaseMessage", release))
    props = node["props"]
    assert node["type"] == "pv-button"
    assert props["buttonType"] == "push"
    assert (props["pressValue"], props["releaseValue"]) == (press, release)
    assert "writesOnPress" not in props
    assert props["pv"] == "X:CMD"
    assert props.get("enabled") is not False


def test_message_text_keeps_its_blanks(tmp_path):
    node = _message(tmp_path, _str("pressMessage", " 4 ") + _str("releaseMessage", " on "))
    assert node["props"]["pressValue"] == " 4 "
    assert node["props"]["releaseValue"] == " on "


@pytest.mark.parametrize("press", ["", "   "])
@pytest.mark.parametrize("release", ["0", "1", "RESET"])
@pytest.mark.writes("caMessageButton")
def test_release_only_message_button_writes_nothing_on_press(tmp_path, press, release):
    """pressMessage empty (blank-only counts as empty) and releaseMessage not: ``writesOnPress`` false
    with the release message as ``releaseValue``; writable, no read-only path."""
    node = _message(tmp_path, _str("pressMessage", press) + _str("releaseMessage", release))
    props = node["props"]
    assert props["writesOnPress"] is False
    assert "pressValue" not in props
    assert props["releaseValue"] == release
    assert props.get("enabled") is not False
    assert not any("read-only" in w for w in node.get("warnings", []))


def test_release_only_message_button_keeps_its_disable_channel_rule(tmp_path):
    node = _message(tmp_path, _str("releaseMessage", "0") + _str("disableChannel", "X:BUSY"))
    assert node["props"].get("enabled") is not False
    assert [rule["targetProperty"] for rule in node["rules"]] == ["enabled"]


@pytest.mark.writes("caMessageButton")
def test_press_message_expanding_empty_through_a_frame_macro_writes_nothing_on_press(tmp_path):
    """The mode is decided from the macro-expanded texts; a caFrame macro P= empties the press message."""
    button = _widget(
        "caMessageButton", _str("channel", "X:CMD") + _str("pressMessage", "$(P)") + _str("releaseMessage", "$(R)")
    )
    frame = _widget("caFrame", _str("macro", "P=,R=1") + button, _geom(0, 0, 200, 100), name="frame")
    (group,) = _convert(tmp_path, frame)["root"]["children"]
    (node,) = group["children"]
    props = node["props"]
    assert props["writesOnPress"] is False
    assert "pressValue" not in props
    assert props["releaseValue"] == "1"
    assert props.get("enabled") is not False


@pytest.mark.writes("caMessageButton")
def test_press_message_holding_a_runtime_macro_is_stated_as_written(tmp_path):
    """A text that still holds a macro only the runtime expands is stated as written; the press writes."""
    node = _message(tmp_path, _str("pressMessage", "$(VAL)") + _str("releaseMessage", "0"))
    assert node["props"]["pressValue"] == "${VAL}"
    assert "writesOnPress" not in node["props"]


@pytest.mark.parametrize("props", ["", _str("pressMessage", "") + _str("releaseMessage", "  ")])
@pytest.mark.writes("caMessageButton")
def test_message_both_empty_writes_nothing(tmp_path, props):
    """Both messages empty after expansion: ``writesOnPress`` false and no ``releaseValue``."""
    node = _message(tmp_path, props)
    assert node["type"] == "pv-button"
    assert node["props"]["writesOnPress"] is False
    assert "pressValue" not in node["props"]
    assert "releaseValue" not in node["props"]
    assert node["props"].get("enabled") is not False
    assert not any("read-only" in w for w in node.get("warnings", []))


@pytest.mark.parametrize("press", ["1", "0", "RESET"])
def test_message_button_with_a_press_value_stays_writable(tmp_path, press):
    """A stated press message is what caQtDM writes on press (lib:7989-8000): nothing defaulted, so it writes."""
    node = _message(tmp_path, _str("pressMessage", press) + _str("releaseMessage", "0"))
    assert node["props"].get("enabled") is not False
    assert not any("read-only" in w for w in node.get("warnings", []))


def test_message_missing_release_writes_only_on_press(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "RESET"))
    assert node["props"]["pressValue"] == "RESET"
    assert "releaseValue" not in node["props"]


def test_message_both_empty_without_channel_warns_it_writes_nothing(tmp_path):
    node = _child(tmp_path, _widget("caMessageButton", ""))
    assert node["props"].get("enabled") is not False
    assert any(w.endswith("the button writes nothing") for w in node["warnings"])


def test_message_macro_text_is_normalized_and_stays_a_string(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "$(VAL)"))
    assert node["props"]["pressValue"] == "${VAL}"


def test_message_label_and_font(tmp_path):
    node = _child(tmp_path, _widget("caMessageButton", _str("label", "Start"), geom=_geom(0, 0, 90, 24)))
    assert node["props"]["label"] == "Start"
    # Fitted inside the 3 px sheet border (camessagebutton.cpp:82-87; epushbutton.cpp:89-98).
    assert node["props"]["fontSize"] == fitted_font_px(None, 90 - 6, 24 - 6, "Start")


def test_message_no_confirmation_added(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1"))
    assert "confirmWrites" not in node["props"]
    assert "confirmText" not in node["props"]


def test_message_static_colours_carried(tmp_path):
    node = _message(
        tmp_path,
        _enum("colorMode", "caMessageButton::Static") + _color("foreground", 0, 0, 0) + _color("background", 1, 2, 3),
    )
    assert node["props"]["foregroundColor"] == "#000000"
    assert node["props"]["backgroundColor"] == "#010203"


# --- disableChannel -------------------------------------------------------------------


def test_disable_channel_becomes_enabled_rule(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1") + _str("disableChannel", "$(P):BUSY"))
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "enabled"
    assert [pv["name"] for pv in rule["pvs"]] == ["${P}:BUSY"]
    assert rule["conditions"] == [{"expression": "{0} == 0", "value": True}]
    assert rule["default"] is False
    assert "enabled" not in node["props"]


def test_no_disable_channel_no_rule(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1") + _str("disableChannel", ""))
    assert not node.get("rules")


def test_own_enabled_false_is_read_only_without_enabled_rule(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1") + _str("disableChannel", "X:BUSY") + _bool("enabled", False))
    assert node["props"]["enabled"] is False
    assert not any(rule["targetProperty"] == "enabled" for rule in node.get("rules", []))
    assert any("read-only" in w for w in node["warnings"])


# --- caToggleButton -------------------------------------------------------------------


@pytest.mark.requirement(7)
@pytest.mark.writes("caToggleButton")
def test_toggle_states_on_and_off_values(tmp_path):
    """Every caToggleButton is a pv-checkbox writing trueValue / falseValue as onValue / offValue;
    values trimmed, integer text as that number, other text as the string."""
    node = _child(
        tmp_path,
        _widget(
            "caToggleButton",
            _str("channel", "X:PWR") + _str("text", "Power") + _str("trueValue", " ON ") + _str("falseValue", "-2"),
        ),
    )
    props = node["props"]
    assert node["type"] == "pv-checkbox"
    assert (props["onValue"], props["offValue"]) == ("ON", -2)
    assert props["pv"] == "X:PWR"
    assert props["label"] == "Power"
    assert props.get("enabled") is not False
    assert "confirmWrites" not in props


@pytest.mark.writes("caToggleButton")
def test_toggle_missing_values_take_the_defaults_one_and_zero(tmp_path):
    """Values missing from the .ui are caQtDM's 1 / 0 (catogglebutton.cpp:58-59), stated too."""
    node = _child(tmp_path, _widget("caToggleButton", _str("channel", "X:PWR")))
    assert node["type"] == "pv-checkbox"
    assert node["props"]["pv"] == "X:PWR"
    assert (node["props"]["onValue"], node["props"]["offValue"]) == (1, 0)


def test_toggle_default_colour_mode_keeps_stylesheet(tmp_path):
    node = _child(tmp_path, _widget("caToggleButton", _str("channel", "X:T") + _color("foreground", 9, 9, 9)))
    # The authored colour is not carried; the colours step puts the Default-mode fallback in its place.
    assert node["props"].get("foregroundColor") != "#090909"


# --- writers and dropped props ---------------------------------------------------------------------


@pytest.mark.parametrize("cls", ["caMessageButton", "caToggleButton"])
def test_writers_recorded(cls):
    node, ctx, widget = _lower(cls, {"channel": "X:W"})
    assert ctx.writers[id(widget)] == "X:W"
    # A caToggleButton with the default values 1 / 0 is a check box.
    assert node.registry_id == {"caMessageButton": "pv-button", "caToggleButton": "pv-checkbox"}[cls]
    assert node.raw_class == cls


@pytest.mark.parametrize("cls", ["caMessageButton", "caToggleButton"])
def test_writers_recorded_without_channel(cls):
    _, ctx, widget = _lower(cls, {})
    assert id(widget) in ctx.writers
    assert ctx.writers[id(widget)] is None


def test_dropped_props_named_and_consumed_props_not():
    node, _, _ = _lower(
        "caMessageButton",
        {
            "channel": "X",
            "label": "L",
            "pressMessage": "1",
            "disableChannel": "D",
            "colorMode": "Static",
            "alignment": "Qt::AlignLeft",
            "toolTip": "tip",
        },
    )
    assert node.dropped_props == ["alignment", "toolTip"]


def test_toggle_dropped_props():
    node, _, _ = _lower("caToggleButton", {"channel": "X", "text": "T", "trueValue": "1", "alignment": "Qt::AlignLeft"})
    assert node.dropped_props == ["alignment"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("12", 12), (" -3 ", -3), ("+7", 7), ("2147483647", 2147483647), ("-2147483648", -2147483648)]
    + [(text, None) for text in ("2147483648", "1.0", "1e0", "0x1", "0b1", "", " ", "ON", "1 2", "1_0")],
)
def test_integer_text(text, expected):
    """Integer text: QString::toInt base 10 after trimming, signed 32-bit."""
    assert buttons.integer_text(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [(t, True) for t in ("12", " -0.5 ", ".5", "5.", "1e3", "+1E-2", "0x10", "0XaF")]
    + [(t, False) for t in ("", " ", "inf", "nan", "1e999", "-0x1", "0x", "0b101", "1_000", "ADD", "1.5x")],
)
def test_number_text(text, expected):
    """Number text: strtod decimal syntax, finite, or 0x / 0X and hex digits only."""
    assert buttons.number_text(text) is expected


# --- The Designer text stands in for a missing label ------------------------------------------


def test_message_without_label_shows_designer_text(tmp_path):
    """caMessageButton with Designer ``text`` and no ``label`` shows the text.

    caMessageButton is a QPushButton; ``setLabel`` overrides the Designer text only when the ``label``
    property is set (caQtDM_QtControls/src/camessagebutton.cpp:63-67), so without one Qt's own ``text``
    is what the operator sees (camessagebutton_8 "hello" in the caQtDM tests screen).
    """
    node = _child(tmp_path, _widget("caMessageButton", _str("channel", "X:CMD") + _str("text", "hello")))
    assert node["props"]["label"] == "hello"
    # Fitted inside the 3 px sheet border (camessagebutton.cpp:82-87; epushbutton.cpp:89-98).
    assert node["props"]["fontSize"] == fitted_font_px(None, 100 - 6, 24 - 6, "hello")
    assert not any("text" in w and "dropped" in w for w in node.get("warnings", []))


def test_message_label_overrides_designer_text(tmp_path):
    """``label`` (set after the inherited ``text``) wins, even when it is empty (camessagebutton.cpp:63-67)."""
    node = _child(tmp_path, _widget("caMessageButton", _str("text", "Reset  :#V") + _str("label", "Reset")))
    assert node["props"]["label"] == "Reset"
    node = _child(tmp_path, _widget("caMessageButton", _str("text", "Reset") + _str("label", "")))
    assert node["props"]["label"] == ""


def test_message_designer_text_is_consumed_not_dropped():
    node, _, _ = _lower("caMessageButton", {"channel": "X", "text": "hello", "pressMessage": "1"})
    assert node.qt_props["text"] == "hello"
    assert "text" not in node.dropped_props


# --- caToggleButton is a check box -----------------------------------------------------


@pytest.mark.writes("caToggleButton")
def test_toggle_with_default_values_is_a_checkbox(tmp_path):
    """caToggleButton is a QCheckBox (caQtDM_QtControls/src/catogglebutton.h:36,
    catogglebutton.cpp:37): a check indicator and its text, not a push button.

    It writes trueValue checked / falseValue unchecked (caqtdm_lib.cpp:7179-7211), 1 / 0 by default
    (catogglebutton.cpp:58-59): exactly what pv-checkbox writes, so the operator sees a check box with
    its text that writes 1 / 0.
    """
    body = _widget(
        "caToggleButton",
        _str("channel", "X:BI") + _str("text", "test text") + _str("trueValue", "1"),
        geom=_geom(10, 10, 120, 20),
    )
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"]["pv"] == "X:BI"
    assert node["props"]["label"] == "test text"
    assert "buttonType" not in node["props"]
    assert "enabled" not in node["props"]


def test_toggle_checkbox_states_its_text_colour(tmp_path):
    """pv-checkbox declares foregroundColor: an authored Static text colour is carried, not warned."""
    body = _widget(
        "caToggleButton",
        _str("channel", "X:BI") + _enum("colorMode", "caToggleButton::Static") + _color("foreground", 22, 5, 254),
    )
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"]["foregroundColor"] == "#1605fe"
    assert not any("foreground" in w for w in node.get("warnings", []))


def test_static_toggle_checkbox_fills_its_box_with_the_authored_background(tmp_path):
    """A Static caToggleButton's sheet ``background-color`` is the box's fill (catogglebutton.cpp:101-104),
    so the authored background is the pv-checkbox's backgroundColor; disconnected it turns white on white."""
    body = _widget(
        "caToggleButton",
        _str("channel", "X:BI") + _enum("colorMode", "caToggleButton::Static") + _color("background", 255, 255, 200),
    )
    node = _child(tmp_path, body)
    assert node["props"]["foregroundColor"] == "#000000"
    assert node["props"]["backgroundColor"] == "#ffffc8"
    assert node["props"]["disconnectedStyle"] == "toggle"
    assert not any("not carried" in w for w in node.get("warnings", []))


def test_static_toggle_checkbox_with_only_a_foreground_has_the_transparent_class_box(tmp_path):
    """A stated foreground makes caQtDM apply its sheet with the class's transparent background
    (catogglebutton.cpp:49, 93): the box is that transparent colour."""
    body = _widget(
        "caToggleButton",
        _str("channel", "X:BI") + _enum("colorMode", "caToggleButton::Static") + _color("foreground", 0, 0, 255),
    )
    node = _child(tmp_path, body)
    assert node["props"]["foregroundColor"] == "#0000ff"
    assert node["props"]["backgroundColor"] == "#c8c8c800"


def test_static_toggle_checkbox_without_colours_keeps_the_palette_base_box(tmp_path):
    """Neither colour in the .ui: setColors returns early on the class colours (catogglebutton.cpp:93), so the
    box keeps the palette Base, white by default."""
    body = _widget("caToggleButton", _str("channel", "X:BI") + _enum("colorMode", "caToggleButton::Static"))
    node = _child(tmp_path, body)
    assert node["props"]["backgroundColor"] == "#ffffff"
    assert node["props"]["disconnectedStyle"] == "toggle"


def test_toggle_checkbox_fits_its_label_beside_the_check_box(tmp_path):
    """caToggleButton fits its font to the text room (WidthAndHeight by default, catogglebutton.cpp:63, 177-185):
    tests.ui's 121x22 "caToggleButton" is drawn small enough to fit beside the viewer's check box."""
    body = _widget(
        "caToggleButton",
        _str("channel", "X:BI") + _str("text", "caToggleButton"),
        geom=_geom(10, 10, 121, 22),
    )
    node = _child(tmp_path, body)
    expected = fitted_font_px(None, 121, 22, "caToggleButton", reserve=buttons.CHECKBOX_INDICATOR_PX)
    assert node["props"]["fontSize"] == expected
    assert expected < fitted_font_px(None, 121, 22, "caToggleButton")
    assert not any("not carried" in w for w in node.get("warnings", []))


def test_toggle_checkbox_font_mode_none_keeps_the_ui_font(tmp_path):
    props = (
        _str("channel", "X:BI")
        + '<property name="fontScaleMode"><enum>caToggleButton::None</enum></property>'
        + '<property name="font"><font><pointsize>12</pointsize></font></property>'
    )
    node = _child(tmp_path, _widget("caToggleButton", props))
    assert node["props"]["fontSize"] == 16


@pytest.mark.writes("caToggleButton")
def test_toggle_with_other_values_is_a_checkbox_stating_them(tmp_path):
    """Values like 5 / 2 (tests.ui catogglebutton) are a pv-checkbox too, writing them;
    the flat pv-button toggle form is gone."""
    body = _widget(
        "caToggleButton",
        _str("channel", "ACM:TEST:AO")
        + _str("text", "toggle value (double)")
        + _enum("colorMode", "caToggleButton::colMode::Static")
        + _color("foreground", 22, 5, 254)
        + _str("trueValue", "5")
        + _str("falseValue", "2"),
    )
    node = _child(tmp_path, body)
    props = node["props"]
    assert node["type"] == "pv-checkbox"
    assert (props["onValue"], props["offValue"]) == (5, 2)
    assert props["foregroundColor"] == "#1605fe"
    assert props.get("enabled") is not False


# --- caQtDM's default button colours ---------------------------------------------------


def test_message_without_colours_gets_caqtdm_grey_and_black(tmp_path):
    """caMessageButton with no colours in the .ui is (0xe8,0xe8,0xe8) with black text
    (caQtDM_QtControls/src/camessagebutton.cpp:38 thisForeColor = Qt::black, :48 setBackground), not the
    viewer's blue button with white text. Its colour mode defaults to Static (:37).
    """
    props = _message(tmp_path, _str("pressMessage", "1"))["props"]
    assert props["backgroundColor"] == "#e8e8e8"
    assert props["foregroundColor"] == "#000000"


def test_message_one_authored_colour_keeps_the_other_default(tmp_path):
    props = _message(tmp_path, _str("pressMessage", "1") + _color("background", 164, 126, 60))["props"]
    assert props["backgroundColor"] == "#a47e3c"
    assert props["foregroundColor"] == "#000000"


@pytest.mark.parametrize(
    ("cls", "background"),
    [
        ("caMessageButton", "#e8e8e8"),  # camessagebutton.cpp:48
        ("caRelatedDisplay", "#a0a0a4"),  # carowcolmenu.cpp:49-51 Qt::gray
        ("caShellCommand", "#a0a0a4"),  # carowcolmenu.cpp:49-51 Qt::gray
        ("caScriptButton", "#efefef"),  # cascriptbutton.cpp:48-49 not applied: Qt's palette Button
    ],
)
def test_button_colours_helper_gives_caqtdm_defaults(cls, background):
    """The helper the navigation lowerers call: caQtDM's own default colours for each button class."""
    widget = CaWidget(cls=cls, name="w", props={}, geometry=None, in_layout=False, element=ET.Element("widget"))
    assert buttons.button_colours(widget) == {"foregroundColor": "#000000", "backgroundColor": background}


def test_button_colours_helper_carries_ui_colours():
    """object_quad caShellCommand_0 "hook": background (164,126,60), foreground white."""
    props = {"foreground": "#ffffff", "background": "#a47e3c"}
    widget = CaWidget(
        cls="caShellCommand", name="w", props=props, geometry=None, in_layout=False, element=ET.Element("widget")
    )
    assert buttons.button_colours(widget) == {"foregroundColor": "#ffffff", "backgroundColor": "#a47e3c"}


# --- caByteController ----------------------------------------------------------


@pytest.mark.writes("caByteController")
def test_byte_controller_writes_one_bit_per_cell(tmp_path):
    """caByteController writes: each bit cell toggles its bit of the channel word and writes the word back
    (Callback_ByteControllerClicked, caqtdm_lib.cpp:8021-8040), so the cells are bit-writing toggle buttons
    that read their state back from the same channel."""
    group = _child(
        tmp_path,
        _widget(
            "caByteController",
            _str("channel", "X:WORD") + '<property name="endBit"><number>1</number></property>',
            _geom(10, 10, 40, 80),
        ),
    )
    assert group["type"] == "group"
    cells = group["children"]
    assert [c["type"] for c in cells] == ["pv-button", "pv-button"]
    for bit, cell in enumerate(cells):
        props = cell["props"]
        assert props["buttonType"] == "toggle"
        assert props["bit"] == bit
        assert props["pv"] == "X:WORD"
        assert props["readbackPV"] == "X:WORD"
        assert props.get("enabled") is not False
        assert "signedWord" not in props


def _controller(tmp_path: Path, direction: str, start: int, end: int) -> dict:
    props = (
        _str("channel", "X:WORD")
        + f'<property name="startBit"><number>{start}</number></property>'
        + f'<property name="endBit"><number>{end}</number></property>'
        + _enum("direction", f"caByteController::{direction}")
    )
    return _child(tmp_path, _widget("caByteController", props, _geom(10, 10, 40, 280)))


@pytest.mark.parametrize("direction", ["Up", "Down"])
@pytest.mark.writes("caByteController")
def test_byte_controller_above_bit_31_has_no_cell_and_signs_bit_31(tmp_path, direction):
    """No cell for a mapped bit outside 0..31, warned once; the cell writing bit 31 states
    ``signedWord`` and writes (the bit-31 read-only path is gone)."""
    group = _controller(tmp_path, direction, 0, 35)
    cells = group["children"]
    assert sorted(cell["props"]["bit"] for cell in cells) == list(range(32))
    (signed,) = [cell for cell in cells if cell["props"].get("signedWord")]
    assert signed["props"]["bit"] == 31
    assert signed["props"]["signedWord"] is True
    assert signed["props"]["label"] == "31"
    assert all(cell["props"].get("enabled") is not False for cell in cells)
    (warning,) = [w for w in group["warnings"] if "outside the 32-bit word" in w]
    assert "32, 33, 34, 35" in warning


@pytest.mark.writes("caByteController")
def test_signed_word_goes_on_the_cell_writing_bit_31_not_the_one_labelled_31(tmp_path):
    """An Up controller over 4..35 maps cell i (labelled 35 - i) to bit 31 - i (cabytecontroller.cpp:106-107):
    the cell labelled 35 writes bit 31, and every cell is inside the word."""
    group = _controller(tmp_path, "Up", 4, 35)
    cells = group["children"]
    assert len(cells) == 32
    (signed,) = [cell for cell in cells if cell["props"].get("signedWord")]
    assert (signed["props"]["label"], signed["props"]["bit"]) == ("35", 31)
    assert not any("outside the 32-bit word" in w for w in group.get("warnings", []))


# --- ------------------------------------------------------------------------------------------


def test_static_message_button_draws_its_outset_border(tmp_path):
    """A non-Default
    caMessageButton sets ``border-width: 3px; border-style: outset`` in its background ``darker(150)``
    (caQtDM_QtControls/src/camessagebutton.cpp:82-87, 111). The node states it as a 3 px outset outline."""
    node = _message(tmp_path, _str("pressMessage", "1"))
    assert node["props"]["outlineWidth"] == 3
    assert node["props"]["outlineStyle"] == "outset"
    assert node["props"]["outlineColor"] == "#9b9b9b"  # #e8e8e8 darker(150)
    assert not any("outset" in w for w in node.get("warnings", []))


def test_default_mode_message_button_has_no_border_warning(tmp_path):
    """colorMode Default clears the button's own sheet (camessagebutton.cpp:71-76): no outset border to lose."""
    node = _message(tmp_path, _str("pressMessage", "1") + _enum("colorMode", "caMessageButton::Default"))
    assert not any("outset" in w for w in node.get("warnings", []))


def test_default_mode_toggle_checkbox_states_the_palette_base_box(tmp_path):
    """In colorMode Default (tests.ui catogglebutton_4/5)
    caQtDM paints the toggle with palette Base behind palette Text on first show
    (caQtDM_QtControls/src/catogglebutton.cpp:97-100 and 210-225), a white box with black text by default.
    pv-checkbox states both; the authored background, which a Default mode does not show, is not used.
    Disconnected, a Default-mode toggle does not change (catogglebutton.cpp:97-100): ``plain``."""
    body = _widget(
        "caToggleButton",
        _str("text", "caToggleButton") + _color("background", 200, 200, 200),
        geom=_geom(300, 240, 121, 22),
    )
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"]["foregroundColor"] == "#000000"
    assert node["props"]["backgroundColor"] == "#ffffff"
    assert node["props"]["disconnectedStyle"] == "plain"
    assert not any("not carried" in w for w in node.get("warnings", []))


def test_toggle_without_channel_is_not_made_read_only_by_its_lowerer(tmp_path):
    """caQtDM never disables a caToggleButton (catogglebutton.cpp sets setAccessW(true) and only
    the channel's write access changes it, caqtdm_lib.cpp:6320). The lowerer leaves it enabled."""
    node, ctx, widget = _lower("caToggleButton", {"text": "t"})
    assert "enabled" not in node.node_props
    assert ctx.writers == {id(widget): None}


# --- Which toggle values are written, and which keep the toggle read-only -----------------


@pytest.mark.parametrize(
    ("true", "false", "channel"),
    [
        ("5", "2", "ACM:TEST:AO"),  # tests.ui catogglebutton (w-579)
        ("2", "0", "ACM:TEST:MBBO"),  # tests.ui catogglebutton_2 (w-585)
        ("RESET", "OFF", "ACM:TEST:MBBO"),  # tests.ui catogglebutton_3 (w-586)
        ("3", "0", "$(DEVICE):TEST-AO"),  # MAIN Alarms binary catogglebutton (w-407)
    ],
)
@pytest.mark.writes("caToggleButton")
def test_toggle_with_values_other_than_one_zero_writes_them(tmp_path, true, false, channel):
    """caQtDM writes trueValue / falseValue (caqtdm_lib.cpp:7179-7211); the checkbox states them, so
    the toggle is writable (it was read-only while the IR had no toggle values)."""
    body = _widget(
        "caToggleButton",
        _str("channel", channel) + _str("text", "t") + _str("trueValue", true) + _str("falseValue", false),
    )
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"].get("enabled") is not False
    assert not any("made read-only" in w for w in node.get("warnings", []))
    expected = [int(v) if v.isdigit() else v for v in (true, false)]
    assert [node["props"]["onValue"], node["props"]["offValue"]] == expected


@pytest.mark.parametrize(("true", "false"), [("10 Hz", "1 Hz"), ("1.5x", "Off"), ("0b1", "0b0"), (" 2 bunches ", "0")])
@pytest.mark.writes("caToggleButton")
@pytest.mark.guards("caToggleButton")
def test_toggle_value_that_only_starts_like_a_number_is_written_as_text(tmp_path, true, false):
    """A state label such as ``10 Hz`` is text: caQtDM writes it as the label on an enum or string channel
    (caqtdm_lib.cpp:7188-7209), so the toggle stays writable and states the trimmed text."""
    body = _widget("caToggleButton", _str("channel", "X:RATE") + _str("trueValue", true) + _str("falseValue", false))
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"].get("enabled") is not False
    assert "hoverLabel" not in node["props"]
    assert not any("made read-only" in w for w in node.get("warnings", []))
    assert node["props"]["onValue"] == true.strip()
    assert node["props"]["offValue"] == (0 if false == "0" else false)


@pytest.mark.parametrize(("true", "false"), [("1", "0"), ("1", "")])
def test_one_zero_toggle_emits_numbers(tmp_path, true, false):
    """The gate's 1/0 caToggleButton: ``onValue: 1`` / ``offValue: 0`` (an empty .ui value is blank)."""
    values = _str("trueValue", true) + (_str("falseValue", false) if false else "")
    node = _child(tmp_path, _widget("caToggleButton", _str("channel", "X:PWR") + values))
    assert node["type"] == "pv-checkbox"
    assert (node["props"]["onValue"], node["props"]["offValue"]) == (1, 0)
    assert "enabled" not in node["props"]


@pytest.mark.parametrize(
    ("true", "false", "bad"),
    [
        ("2.5", "0", "2.5"),
        ("1", "0x1", "0x1"),
        ("2147483648", "0", "2147483648"),
        ("10 Hz", "2.5", "2.5"),
        ("1", "  ", "''"),
        ("1.0", "0", "1.0"),
        ("1e0", "0", "1e0"),
    ],
)
@pytest.mark.writes("caToggleButton")
@pytest.mark.guards("caToggleButton")
def test_toggle_value_that_is_a_number_but_not_whole_or_blank_is_read_only(tmp_path, true, false, bad):
    """README write guard: a value blank or reading as a number without being integer text keeps the
    toggle read-only (caQtDM writes 0 for it on an integer channel); it is still a pv-checkbox."""
    body = _widget("caToggleButton", _str("channel", "X:MODE") + _str("trueValue", true) + _str("falseValue", false))
    node = _child(tmp_path, body)
    assert node["type"] == "pv-checkbox"
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"].startswith("Read-only: caQtDM writes ")
    assert f"and {bad} is not a whole number" in node["props"]["hoverLabel"]
    (warning,) = [w for w in node["warnings"] if "made read-only" in w]
    assert "blank or reads as a number" in warning


def test_static_message_button_emits_no_border_props(tmp_path):
    """The button border (borderWidth/borderStyle) is withdrawn from the viewer branch. The
    edge is the IR's resting outline, never a border prop."""
    node = _message(tmp_path, _str("pressMessage", "1"))
    assert not {"borderWidth", "borderStyle", "borderColor"} & set(node["props"])
    assert node["props"]["outlineStyle"] == "outset"


# --- Each read-only button says why where the operator sees it -----------------------


def test_read_only_message_button_names_its_reason_in_its_hover_label(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1") + '<property name="enabled"><bool>false</bool></property>')
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"] == "Read-only: disabled in the .ui file (Qt enabled is false)"
    assert node["props"]["hoverLabelAlways"] is True


def test_writable_message_button_has_no_hover_label(tmp_path):
    node = _message(tmp_path, _str("pressMessage", "1"))
    assert "hoverLabel" not in node["props"]


def test_read_only_toggle_names_the_values_caqtdm_writes(tmp_path):
    body = _widget("caToggleButton", _str("channel", "X:MODE") + _str("trueValue", "RESET") + _str("falseValue", "2.5"))
    node = _child(tmp_path, body)
    assert node["props"]["enabled"] is False
    assert (
        node["props"]["hoverLabel"] == "Read-only: caQtDM writes RESET/2.5, and 2.5 is not a whole number it can write"
    )
    assert node["props"]["hoverLabelAlways"] is True
