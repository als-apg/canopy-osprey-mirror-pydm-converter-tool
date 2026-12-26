"""Tests for the caQtDM text lowerers (:mod:`pydmconverter.caqtdm.widgets.text`).

Rules from the semantics note (caQtDM source at commit bf3df34):

- Section 5, FormatType (calineedit.h:124-125): decimal, exponential, engr_notation, compact and string
  have IR formats (the exponent ones with exponentForm printf); truncated, utruncated, enumeric,
  hexadecimal, octal, the sexagesimal formats and user formats become the formatTemplate caQtDM prints.
- Section 5: precision is the channel's unless precisionMode=User; it is capped at 17; a negative
  precision with decimal prints ``%.{-p}le``. ``unitsEnabled`` appends the units.
- Section 4: readouts default to colorMode Default (stylesheet colours), so only Static and
  Alarm_Static carry the authored colours; caLabel Default clears the stylesheet, Static/Alarm keep them.
- Section 5, fontScaleMode: a missing mode means WidthAndHeight; None keeps the Designer font.
- Section 1: caLineDraw direction Up/Down and caLabelVertical are turned text: textDirection.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.fonts import FLOOR_FONT_PX, fitted_font_px, text_em
from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import text
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, enum as _enum, geom as _geom, number as _num, string as _str


def _color(name: str, r: int, g: int, b: int, alpha: int | None = None) -> str:
    a = f' alpha="{alpha}"' if alpha is not None else ""
    return f'<property name="{name}"><color{a}><red>{r}</red><green>{g}</green><blue>{b}</blue></color></property>'


def _ui(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n'
    )


def _widget(cls: str, props: str, geom: str = _geom(10, 10, 120, 20), name: str = "w") -> str:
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


def _lower(body: str):
    """Lower the single widget directly, to see what never reaches the wire (dropped_props)."""
    screen = parse_caqtdm_ui(_ui(body).encode())
    (widget,) = screen.root.children
    return text.LOWERERS[widget.cls](widget, Context(screen=screen))


STATIC = _enum("colorMode", "caLineEdit::Static")
USER_PREC_4 = _enum("precisionMode", "caLineEdit::User") + _num("precision", 4)


# --------------------------------------------------------------------------
# Registration


def test_registers_exactly_the_text_classes():
    """The caQtDM text classes, and the plain Qt text classes whose content the .ui front-end does not read."""
    assert set(text.LOWERERS) == {
        "caLineEdit",
        "caLineDraw",
        "caMultiLineString",
        "caLabel",
        "caLabelVertical",
        "QLabel",
        "QTextEdit",
        "QTextBrowser",
        "QLineEdit",
    }


@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw", "caMultiLineString"])
@pytest.mark.requirement(2)
def test_readouts_become_pv_label_with_channel(tmp_path, cls):
    node = _child(tmp_path, _widget(cls, _str("channel", "SR:CURRENT") + STATIC))
    assert node["type"] == "pv-label"
    assert node["props"]["pv"] == "SR:CURRENT"
    assert node["geometry"] == {"x": 10, "y": 10, "width": 120, "height": 20}


@pytest.mark.parametrize("cls", ["caLabel", "caLabelVertical"])
def test_labels_become_text_label(tmp_path, cls):
    node = _child(tmp_path, _widget(cls, _str("text", "Beam current")))
    assert node["type"] == "text-label"
    assert node["props"]["text"] == "Beam current"


def test_empty_channel_emits_no_pv(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "") + STATIC))
    assert "pv" not in node["props"]


def test_label_text_macro_keeps_caqtdm_spelling(tmp_path):
    """caQtDM shows a macro it has no value for as written (caQtDM_Lib.cpp treatMacro,
    4107-4230), so a label's plain ``$(SEC)`` stays ``$(SEC)`` — substituted by the runtime when the caller
    passes SEC, verbatim otherwise — and is not declared with the blanking default ``""``."""
    wire = _convert(tmp_path, _widget("caLabel", _str("text", "Sector $(SEC)")))
    (node,) = wire["root"]["children"]
    assert node["props"]["text"] == "Sector $(SEC)"
    assert "SEC" not in {m["name"] for m in wire.get("macros", [])}
    assert any("$(SEC)" in w for w in node["warnings"])


def test_readout_channel_macro_is_normalised(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "$(P):VAL") + STATIC))
    assert node["props"]["pv"] == "${P}:VAL"


# --------------------------------------------------------------------------
# Format and precision


@pytest.mark.parametrize(
    ("ca_format", "ir_format"),
    [
        ("decimal", "decimal"),
        ("exponential", "exponential"),
        ("engr_notation", "engineering"),
        ("compact", "compact"),
        ("string", "string"),
    ],
)
@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw"])
def test_format_types_the_target_shows(tmp_path, cls, ca_format, ir_format):
    node = _child(tmp_path, _widget(cls, _str("channel", "X") + _enum("formatType", f"{cls}::{ca_format}") + STATIC))
    assert node["props"]["format"] == ir_format
    assert not any("formatType" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(
    ("ca_format", "template"),
    [
        ("sexagesimal", "%.0f"),
        ("sexagesimal_hms", "%.0f"),
        ("sexagesimal_dms", "%.0f"),
        ("octal", "O%llo"),
        ("truncated", "%lld"),
        ("utruncated", "%llu"),
        ("enumeric", "%lld"),
        ("hexadecimal", "0x%llx"),
    ],
)
@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw"])
def test_format_types_become_the_template_caqtdm_prints(tmp_path, cls, ca_format, template):
    """caQtDM prints these with a fixed printf format (calineedit.cpp:411-431); the sexagesimal formats set
    none and print the constructor's "%.0f". That format is the formatTemplate, which overrides format and
    precision, so neither is stated and nothing is warned or dropped."""
    body = _widget(cls, _str("channel", "X") + _enum("formatType", f"{cls}::{ca_format}") + USER_PREC_4 + STATIC)
    node = _child(tmp_path, body)
    assert node["props"]["formatTemplate"] == template
    assert "format" not in node["props"] and "precision" not in node["props"]
    assert not any("format" in w for w in node.get("warnings", []))
    assert "formatType" not in _lower(body).dropped_props


def test_unknown_format_type_is_dropped_and_listed(tmp_path):
    body = _widget("caLineEdit", _str("channel", "X") + _enum("formatType", "caLineEdit::bogus") + STATIC)
    node = _child(tmp_path, body)
    assert "format" not in node["props"] and "formatTemplate" not in node["props"]
    assert text.FORMAT_WARNING.format(widget="w", format="bogus") in node["warnings"]
    assert "formatType" in _lower(body).dropped_props


def test_absent_format_type_leaves_default_format(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + STATIC))
    assert "format" not in node["props"]


def test_precision_mode_user_carries_precision(tmp_path):
    props = _str("channel", "X") + _enum("precisionMode", "caLineEdit::User") + _num("precision", 3) + STATIC
    node = _child(tmp_path, _widget("caLineEdit", props))
    assert node["props"]["precision"] == 3
    assert node["props"]["precisionFromPV"] is False


def test_precision_mode_channel_uses_channel_precision(tmp_path):
    body = _widget("caLineEdit", _str("channel", "X") + _num("precision", 3) + STATIC)
    node = _child(tmp_path, body)
    assert "precision" not in node["props"]
    assert "precisionFromPV" not in node["props"]
    assert "precision" in _lower(body).dropped_props


def test_precision_is_capped_at_17(tmp_path):
    props = _str("channel", "X") + _enum("precisionMode", "caLineEdit::User") + _num("precision", 25) + STATIC
    assert _child(tmp_path, _widget("caLineEdit", props))["props"]["precision"] == 17


def test_negative_precision_with_decimal_is_exponential(tmp_path):
    props = _str("channel", "X") + _enum("precisionMode", "caLineEdit::User") + _num("precision", -4) + STATIC
    node = _child(tmp_path, _widget("caLineEdit", props))
    assert node["props"]["precision"] == 4
    assert node["props"]["format"] == "exponential"


def test_units_enabled_becomes_show_units(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + _bool("unitsEnabled", True) + STATIC))
    assert node["props"]["showUnits"] is True


def test_multi_line_string_shows_text(tmp_path):
    node = _child(tmp_path, _widget("caMultiLineString", _str("channel", "X") + STATIC))
    assert node["props"]["format"] == "string"


# --------------------------------------------------------------------------
# Alignment


def test_readout_alignment_set_is_carried(tmp_path):
    align = '<property name="alignment"><set>Qt::AlignRight|Qt::AlignVCenter</set></property>'
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + align + STATIC))
    assert node["props"]["align"] == "right"


def test_line_draw_alignment_enum_is_carried(tmp_path):
    node = _child(
        tmp_path, _widget("caLineDraw", _str("channel", "X") + _enum("alignment", "caLineDraw::Center") + STATIC)
    )
    assert node["props"]["align"] == "center"


def test_label_without_alignment_is_centred(tmp_path):
    assert _child(tmp_path, _widget("caLabel", _str("text", "a")))["props"]["align"] == "center"


def test_label_alignment_is_carried(tmp_path):
    align = '<property name="alignment"><set>Qt::AlignLeft|Qt::AlignVCenter</set></property>'
    assert _child(tmp_path, _widget("caLabel", _str("text", "a") + align))["props"]["align"] == "left"


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ("Qt::AlignHCenter|Qt::AlignTop", "top"),
        ("Qt::AlignRight|Qt::AlignBottom", "bottom"),
        ("Qt::AlignLeft|Qt::AlignVCenter", None),
        ("Qt::AlignCenter", None),
        # No vertical flag: QLabel draws the text at the top (qpainter.cpp qt_format_text: yoff only for
        # AlignVCenter or AlignBottom).
        ("Qt::AlignLeading|Qt::AlignLeft", "top"),
    ],
)
def test_label_vertical_alignment_is_carried(tmp_path, flags, expected):
    """caLabel is an ESimpleLabel, a QLabel, which places its text by the whole alignment set
    (esimplelabel.cpp ctor; CameraExpert.ui caLabel_21 AlignHCenter|AlignTop)."""
    align = f'<property name="alignment"><set>{flags}</set></property>'
    props = _child(tmp_path, _widget("caLabel", _str("text", "a") + align, _geom(10, 10, 206, 38)))["props"]
    assert props.get("verticalAlign") == expected


def test_label_without_alignment_is_vertically_centred(tmp_path):
    assert "verticalAlign" not in _child(tmp_path, _widget("caLabel", _str("text", "a")))["props"]


@pytest.mark.parametrize("direction", ["Up", "Down"])
def test_label_vertical_without_alignment_is_centred(tmp_path, direction):
    """caLabelVertical's constructor calls setAlignment(Center) (calabelvertical.cpp:42); Designer omits it."""
    body = _widget("caLabelVertical", _str("text", "a") + _enum("direction", f"caLabelVertical::{direction}"))
    assert _child(tmp_path, body)["props"]["align"] == "center"


def test_label_vertical_alignment_enum(tmp_path):
    node = _child(
        tmp_path, _widget("caLabelVertical", _str("text", "a") + _enum("alignment", "caLabelVertical::Right"))
    )
    assert node["props"]["align"] == "right"


# --------------------------------------------------------------------------
# Colours


FG = _color("foreground", 10, 20, 30)
BG = _color("background", 200, 210, 220)


@pytest.mark.parametrize("mode", ["Static", "Alarm_Static"])
def test_readout_static_colours_in_static_modes(tmp_path, mode):
    props = _str("channel", "X") + FG + BG + _enum("colorMode", f"caLineEdit::{mode}")
    node = _child(tmp_path, _widget("caLineEdit", props))
    assert node["props"]["foregroundColor"] == "#0a141e"
    assert node["props"]["backgroundColor"] == "#c8d2dc"


@pytest.mark.parametrize("mode", [None, "Default", "Alarm_Default"])
def test_readout_default_modes_take_stylesheet_colours(tmp_path, mode):
    colour_mode = _enum("colorMode", f"caLineEdit::{mode}") if mode else ""
    body = _widget("caLineEdit", _str("channel", "X") + FG + BG + colour_mode)
    node = _child(tmp_path, body)
    # The authored colours are not carried; the colours step shows its Default-mode fallback colours.
    assert node["props"].get("foregroundColor") != "#0a141e"
    assert node["props"].get("backgroundColor") != "#c8d2dc"
    # colorMode and the colours are read here or by the alarm-colours step, never listed as dropped.
    assert not {"foreground", "background", "colorMode"} & set(_lower(body).dropped_props)


def test_readout_colour_mode_qt6_spelling(tmp_path):
    props = _str("channel", "X") + FG + _enum("colorMode", "caLineEdit::colorMode::Static")
    assert _child(tmp_path, _widget("caLineEdit", props))["props"]["foregroundColor"] == "#0a141e"


def test_transparent_background_keeps_alpha(tmp_path):
    props = _str("channel", "X") + _color("background", 1, 2, 3, alpha=0) + STATIC
    assert _child(tmp_path, _widget("caLineEdit", props))["props"]["backgroundColor"] == "#01020300"


@pytest.mark.parametrize("mode", [None, "Static", "Alarm"])
def test_label_colours_in_static_and_alarm_modes(tmp_path, mode):
    colour_mode = _enum("colMode", f"caLabel::{mode}") if mode else ""
    node = _child(tmp_path, _widget("caLabel", _str("text", "a") + FG + BG + colour_mode))
    assert node["props"]["foregroundColor"] == "#0a141e"
    assert node["props"]["backgroundColor"] == "#c8d2dc"


def test_label_default_mode_takes_stylesheet_colours(tmp_path):
    node = _child(tmp_path, _widget("caLabel", _str("text", "a") + FG + BG + _enum("colMode", "caLabel::Default")))
    # The authored colours are not carried; the colours step shows its Default-mode fallback colours.
    assert node["props"].get("foregroundColor") != "#0a141e"
    assert node["props"].get("backgroundColor") != "#c8d2dc"


@pytest.mark.parametrize(
    ("cls", "mode"),
    [
        ("caLabel", None),
        ("caLabel", "caLabel::Static"),
        ("caLabelVertical", None),
        ("caLabelVertical", "caLabelVertical::Static"),
    ],
)
def test_label_without_foreground_is_black(tmp_path, cls, mode):
    """caLabel and caLabelVertical draw black when the .ui names no foreground (calabel.cpp:38 thisForeColor =
    Qt::black, calabelvertical.cpp:35); in their static modes their own colours beat every stylesheet."""
    props = _str("text", "a") + (_enum("colMode" if cls == "caLabel" else "colorMode", mode) if mode else "")
    assert _child(tmp_path, _widget(cls, props))["props"]["foregroundColor"] == "#000000"


def test_label_vertical_colours(tmp_path):
    node = _child(
        tmp_path, _widget("caLabelVertical", _str("text", "a") + FG + _enum("colorMode", "caLabelVertical::Static"))
    )
    assert node["props"]["foregroundColor"] == "#0a141e"


# --------------------------------------------------------------------------
# Fonts


def test_readout_font_is_fitted_to_the_box(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + STATIC, geom=_geom(0, 0, 120, 30)))
    assert node["props"]["fontSize"] == fitted_font_px(None, 120, 30, None)


def test_label_font_is_fitted_to_its_text(tmp_path):
    node = _child(tmp_path, _widget("caLabel", _str("text", "A long label text"), geom=_geom(0, 0, 60, 40)))
    assert node["props"]["fontSize"] == fitted_font_px("WidthAndHeight", 60, 40, "A long label text")


def test_font_scale_none_keeps_designer_font(tmp_path):
    font = '<property name="font"><font><pointsize>12</pointsize></font></property>'
    props = _str("text", "a") + font + _enum("fontScaleMode", "caLabel::None")
    widget = _lower(_widget("caLabel", props))
    node = _child(tmp_path, _widget("caLabel", props))
    assert node["props"]["fontSize"] == widget.qt_props["fontSize"]
    assert (
        widget.qt_props["fontSize"]
        == parse_caqtdm_ui(_ui(_widget("caLabel", props)).encode()).root.children[0].props["fontSize"]
    )


def test_font_scale_height_mode(tmp_path):
    props = _str("text", "a very very long text") + _enum("fontScaleMode", "caLabel::Height")
    node = _child(tmp_path, _widget("caLabel", props, geom=_geom(0, 0, 40, 30)))
    assert node["props"]["fontSize"] == fitted_font_px("Height", 40, 30, "a very very long text")


# --------------------------------------------------------------------------
# Vertical text and dropped properties


@pytest.mark.parametrize("direction", ["Up", "Down"])
def test_line_draw_vertical_direction_is_text_direction(tmp_path, direction):
    body = _widget("caLineDraw", _str("channel", "X") + _enum("direction", f"caLineDraw::{direction}") + STATIC)
    node = _child(tmp_path, body)
    assert node["props"]["textDirection"] == direction.lower()
    assert not any("vertical" in w for w in node.get("warnings", []))
    assert "direction" not in _lower(body).dropped_props


def test_line_draw_horizontal_direction_is_silent(tmp_path):
    body = _widget("caLineDraw", _str("channel", "X") + _enum("direction", "caLineDraw::Horizontal") + STATIC)
    node = _child(tmp_path, body)
    assert "textDirection" not in node["props"]
    assert not any("vertical" in w for w in node.get("warnings", []))
    assert "direction" not in _lower(body).dropped_props


@pytest.mark.parametrize("direction", ["Up", "Down"])
def test_label_vertical_direction_is_text_direction(tmp_path, direction):
    body = _widget("caLabelVertical", _str("text", "a") + _enum("direction", f"caLabelVertical::{direction}"))
    node = _child(tmp_path, body)
    assert node["type"] == "text-label"
    assert node["props"]["textDirection"] == direction.lower()
    assert not any("vertical" in w for w in node.get("warnings", []))
    assert "direction" not in _lower(body).dropped_props


def test_label_vertical_without_direction_defaults_to_down(tmp_path):
    """caLabelVertical's constructor calls setDirection(Down) (calabelvertical.cpp:41); Designer omits it."""
    node = _child(tmp_path, _widget("caLabelVertical", _str("text", "a")))
    assert node["props"]["textDirection"] == "down"


def test_label_vertical_font_fits_the_turned_box(tmp_path):
    """The turned text runs along the box height and its line is the box width (calabelvertical.cpp:130-143)."""
    node = _child(tmp_path, _widget("caLabelVertical", _str("text", "Vertical"), geom=_geom(0, 0, 20, 120)))
    assert node["props"]["fontSize"] == fitted_font_px(None, 120, 20, "Vertical")


def test_uncarried_properties_are_listed_in_source_order():
    props = (
        _str("channel", "X")
        + _str("toolTip", "tip")
        + _bool("framePresent", True)
        + STATIC
        + _enum("alarmHandling", "caLineEdit::onBackground")
        + _enum("limitsMode", "caLineEdit::User")
        + _num("maxLength", 4)
    )
    node = _lower(_widget("caLineEdit", props))
    assert node.dropped_props == ["toolTip", "maxLength"]


def test_label_visibility_props_are_left_for_the_visibility_step():
    props = (
        _str("text", "a")
        + _str("channel", "X")
        + _enum("visibility", "caLabel::IfNotZero")
        + _str("visibilityCalc", "A")
    )
    node = _lower(_widget("caLabel", props))
    assert node.dropped_props == []
    assert "channel" not in node.qt_props


def test_lowered_node_shape():
    node = _lower(_widget("caLineEdit", _str("channel", "X") + STATIC, geom=_geom(3, 4, 50, 20)))
    assert node.qt_class == "PyDMLabel"
    assert node.registry_id == "pv-label"
    assert node.raw_class == "caLineEdit"
    assert node.geometry == (3, 4, 50, 20)
    label = _lower(_widget("caLabel", _str("text", "a")))
    assert (label.qt_class, label.registry_id, label.raw_class) == ("QLabel", "text-label", "caLabel")


# --------------------------------------------------------------------------
# Plain Qt text content, rich text, vertical caLineDraw font,
# unresolved label macros, fonts that fit the box

_QT_HTML = (
    '&lt;!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0//EN"&gt;&lt;html&gt;&lt;head&gt;'
    '&lt;meta name="qrichtext" content="1" /&gt;&lt;style type="text/css"&gt;p, li { white-space: pre-wrap; }'
    "&lt;/style&gt;&lt;/head&gt;&lt;body style=\" font-family:'Sans Serif'; font-size:9pt;\"&gt;"
    '&lt;p&gt;&lt;span style=" font-weight:600;"&gt;caLed:&lt;/span&gt;&lt;/p&gt;'
    '&lt;p style="-qt-paragraph-type:empty;"&gt;&lt;br /&gt;&lt;/p&gt;'
    "&lt;ul&gt;&lt;li&gt;bits &amp;amp; alarms&lt;/li&gt;&lt;li&gt;circular or rectangular&lt;/li&gt;&lt;/ul&gt;"
    "&lt;/body&gt;&lt;/html&gt;"
)
_PLAIN = "caLed:\n\n• bits & alarms\n• circular or rectangular"


@pytest.mark.parametrize("cls", ["QTextEdit", "QTextBrowser"])
def test_text_edit_html_is_carried_as_plain_text(tmp_path, cls):
    """A QTextEdit/QTextBrowser (aliased to a text-label) carries its ``html`` as plain text, its
    paragraphs, blank line and list items kept — never an empty label the viewer fills with "Label"."""
    node = _child(tmp_path, _widget(cls, _str("html", _QT_HTML), geom=_geom(0, 0, 500, 200)))
    assert node["type"] == "text-label"
    assert node["props"]["text"] == _PLAIN
    assert node["props"]["backgroundColor"] == "#ffffff"  # Qt's Base colour behind an edit widget
    assert any("rich text formatting" in w for w in node["warnings"])


def test_text_edit_plain_text_property(tmp_path):
    """``plainText`` is read when there is no ``html``."""
    node = _child(tmp_path, _widget("QTextEdit", _str("plainText", "line one\nline two"), geom=_geom(0, 0, 300, 80)))
    assert node["props"]["text"] == "line one\nline two"
    assert not any("rich text" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(("cls", "padding"), [("QTextEdit", 4), ("QTextBrowser", 4), ("QLabel", None)])
def test_text_edit_insets_its_text_by_the_document_margin(tmp_path, cls, padding):
    """QTextDocument's documentMargin (4 px) insets a QTextEdit's / QTextBrowser's text; a QLabel has none."""
    key = "text" if cls == "QLabel" else "plainText"
    node = _child(tmp_path, _widget(cls, _str(key, "help"), geom=_geom(0, 0, 200, 60)))
    assert node["props"].get("padding") == padding


@pytest.mark.parametrize(
    ("cls", "array_text"), [("caLineEdit", "first"), ("caLineDraw", "first"), ("caMultiLineString", None)]
)
def test_readout_of_a_string_array_shows_what_caqtdm_shows(tmp_path, cls, array_text):
    """caLineEdit and caLineDraw show a string array's first string (caqtdm_lib.cpp:6005-6009,
    calinedraw.cpp:1079-1082); caMultiLineString each string on its own line, the spec default."""
    node = _child(tmp_path, _widget(cls, _str("channel", "DEV:NAMES")))
    assert node["props"].get("arrayText") == array_text


def test_text_edit_wraps_long_paragraphs_to_the_box(tmp_path):
    """QTextEdit wraps at the widget width (lineWrapMode WidgetWidth), so long help text is broken at
    spaces into lines that fit, at Qt's default size when they fit the height."""
    words = " ".join(["word"] * 40)
    node = _child(tmp_path, _widget("QTextEdit", _str("plainText", words), geom=_geom(0, 0, 200, 200)))
    lines = node["props"]["text"].split("\n")
    px = node["props"]["fontSize"]
    assert len(lines) > 1
    assert px == text.QT_DEFAULT_FONT_PX
    assert all(text_em(line) * px <= 200 - 4 for line in lines)
    assert len(lines) * 1.2 * px <= 200 - 2


def test_text_edit_too_long_for_its_box_keeps_qt_font_and_warns(tmp_path):
    """Qt does not scale a QTextEdit; where caQtDM scrolls, the text keeps Qt's default font and
    is clipped, with a warning (only caQtDM classes shrink their font)."""
    words = " ".join(["word"] * 200)
    node = _child(tmp_path, _widget("QTextEdit", _str("plainText", words), geom=_geom(0, 0, 200, 60), name="te"))
    assert node["props"]["fontSize"] == text.QT_DEFAULT_FONT_PX
    assert any("te:" in w and "clipped" in w for w in node["warnings"])


def test_empty_line_edit_is_blank_not_default_label(tmp_path):
    """An empty QLineEdit is a blank white box (text ""), warned to be static."""
    node = _child(tmp_path, _widget("QLineEdit", "", name="le"))
    assert node["type"] == "text-label"
    assert node["props"]["text"] == ""
    assert node["props"]["backgroundColor"] == "#ffffff"
    assert any("le:" in w and "static" in w for w in node["warnings"])


def test_line_edit_text_is_carried(tmp_path):
    node = _child(tmp_path, _widget("QLineEdit", _str("text", "hello")))
    assert node["props"]["text"] == "hello"


def test_text_browser_takes_macros_text_edit_does_not(tmp_path):
    """caQtDM substitutes macros in a QTextBrowser only (caQtDM_Lib.cpp treatMacro callers)."""
    browser = _child(tmp_path, _widget("QTextBrowser", _str("plainText", "dev $(D=x)")))
    edit = _child(tmp_path, _widget("QTextEdit", _str("plainText", "dev $(D=x)")))
    assert browser["props"]["text"] == "dev ${D=x}"
    assert edit["props"]["text"] == "dev $(D=x)"


def test_qlabel_with_pixmap_is_left_to_the_ui_front_end():
    pixmap = '<property name="pixmap"><pixmap>img.png</pixmap></property>'
    node = _lower(_widget("QLabel", pixmap))
    assert "text" not in node.qt_props
    assert "fontSize" not in node.qt_props


_RICH = (
    '&lt;html&gt;&lt;head/&gt;&lt;body&gt;&lt;p&gt;defined &lt;span style=" font-weight:600; '
    'color:#ff0000;"&gt;soft&lt;/span&gt; channels&lt;/p&gt;&lt;p&gt;second&lt;br/&gt;third&lt;/p&gt;'
    "&lt;/body&gt;&lt;/html&gt;"
)


def test_rich_text_qlabel_becomes_plain_text(tmp_path):
    """Qt rich text in a QLabel is shown as plain text with its line breaks, never as the markup; the
    formatting is warned dropped."""
    node = _child(tmp_path, _widget("QLabel", _str("text", _RICH), geom=_geom(0, 0, 300, 90), name="rl"))
    assert node["props"]["text"] == "defined soft channels\nsecond\nthird"
    assert "runs" not in node["props"]
    assert any("rl:" in w and "rich text formatting" in w for w in node["warnings"])


@pytest.mark.parametrize("cls", ["caLabel", "caLabelVertical"])
def test_rich_text_calabel_becomes_runs(tmp_path, cls):
    """A caLabel's rich text (ESimpleLabel, a QLabel with textFormat AutoText) is carried as runs,
    with the runs' plain text in ``text``; the styles no run carries (Qt's 12 px paragraph spacing here) are
    warned by name, and the dropped-formatting warning is gone."""
    node = _child(tmp_path, _widget(cls, _str("text", _RICH), geom=_geom(0, 0, 300, 90), name="rl"))
    assert node["props"]["runs"] == [
        {"text": "defined "},
        {"text": "soft", "bold": True, "color": "#ff0000"},
        {"text": " channels\nsecond\nthird"},
    ]
    assert node["props"]["text"] == "defined soft channels\nsecond\nthird"
    assert text.RUNS_STYLE_WARNING.format(widget="rl", styles="paragraph spacing") in node["warnings"]
    assert not any("rich text formatting" in w for w in node["warnings"])
    # the font is fitted to the plain lines, not to the markup
    if cls == "caLabel":
        assert node["props"]["fontSize"] == fitted_font_px(None, 300, 90, "defined soft channels\nsecond\nthird")


def test_rich_text_calabel_without_formatting_has_no_runs(tmp_path):
    """A paragraph with no run style (tests.ui calabel_7) stays plain text, with no warning."""
    rich = "&lt;html&gt;&lt;head/&gt;&lt;body&gt;&lt;p&gt;defined soft channels&lt;/p&gt;&lt;/body&gt;&lt;/html&gt;"
    node = _child(tmp_path, _widget("caLabel", _str("text", rich), geom=_geom(0, 0, 300, 40), name="rl"))
    assert node["props"]["text"] == "defined soft channels"
    assert "runs" not in node["props"]
    assert not any("rich text" in w for w in node.get("warnings", []))


def test_rich_text_calabel_style_no_run_carries_is_warned_by_name(tmp_path):
    rich = '&lt;p&gt;&lt;s&gt;old&lt;/s&gt; &lt;span style="font-family:Courier; background-color:#ff0"&gt;x&lt;/span&gt;&lt;/p&gt;'
    node = _child(tmp_path, _widget("caLabel", _str("text", rich), geom=_geom(0, 0, 300, 40), name="rl"))
    assert "runs" not in node["props"]
    assert node["props"]["text"] == "old x"
    styles = "strikethrough, font family, background colour"
    assert text.RUNS_STYLE_WARNING.format(widget="rl", styles=styles) in node["warnings"]


def test_rich_text_calabel_runs_take_macros(tmp_path):
    """Displayed-text macros apply to each run as to the plain text; ``text`` stays the runs joined."""
    rich = '&lt;p&gt;&lt;span style=" font-size:10pt;"&gt;Camera: $(NAME)&lt;/span&gt;&lt;/p&gt;'
    node = _child(tmp_path, _widget("caLabel", _str("text", rich), geom=_geom(0, 0, 300, 40), name="rl"))
    (run,) = node["props"]["runs"]
    assert run["fontSize"] == 13 and "NAME" in run["text"]
    assert node["props"]["text"] == run["text"]


@pytest.mark.parametrize(
    ("rich", "runs", "lost"),
    [
        (
            "<b>b <i>bi</i></b> p<br/>n",
            [{"text": "b ", "bold": True}, {"text": "bi", "bold": True, "italic": True}, {"text": " p\nn"}],
            [],
        ),
        (
            '<font color="#0f0">g</font><u>u</u>',
            [{"text": "g", "color": "#00ff00"}, {"text": "u", "underline": True}],
            [],
        ),
        ('<p style="margin-top:0px; margin-bottom:0px;">a</p><p style="margin-top:0px;">b</p>', [{"text": "a\nb"}], []),
        (
            '<p align="right"><span style="font-weight:400; font-size:9px">a</span></p>',
            [{"text": "a", "bold": False, "fontSize": 9}],
            ["paragraph alignment"],
        ),
        (
            "<ul><li>one</li><li><b>two</b></li></ul>",
            [{"text": "\u2022 one\n\u2022 "}, {"text": "two", "bold": True}],
            ["list layout"],
        ),
        (
            '<span style="text-decoration: underline line-through; font-size: large">x</span>',
            [{"text": "x", "underline": True}],
            ["strikethrough", "font size"],
        ),
    ],
)
def test_rich_runs(rich, runs, lost):
    found, uncarried = text.rich_runs(rich, "Qt::AlignCenter")
    assert found == runs
    assert uncarried == lost
    assert "".join(run["text"] for run in found) == text.rich_to_plain(rich)


def test_plain_text_format_keeps_markup(tmp_path):
    props = _str("text", "&lt;b&gt;x&lt;/b&gt;") + _enum("textFormat", "Qt::PlainText")
    node = _child(tmp_path, _widget("caLabel", props))
    assert node["props"]["text"] == "<b>x</b>"


def test_text_that_only_contains_a_tag_later_is_not_rich(tmp_path):
    node = _child(tmp_path, _widget("caLabel", _str("text", "a &lt; b")))
    assert node["props"]["text"] == "a < b"
    assert not node.get("warnings")


@pytest.mark.parametrize("direction", ["Up", "Down"])
def test_vertical_line_draw_font_fits_the_turned_box(tmp_path, direction):
    """Turned caLineDraw text runs along the 100 px box height, its line the 25 px width (calinedraw.cpp:641-655),
    so the font is fitted to a 100x25 box, never below the readable floor."""
    body = _widget(
        "caLineDraw",
        _str("channel", "X") + _enum("direction", f"caLineDraw::{direction}") + STATIC,
        geom=_geom(0, 0, 25, 100),
    )
    node = _child(tmp_path, body)
    px = node["props"]["fontSize"]
    assert px == fitted_font_px(None, 100, 25, "00.00", mono=True)
    assert px >= FLOOR_FONT_PX  # Never below the readable floor
    assert node["props"]["textDirection"] == direction.lower()


def test_unresolved_label_macro_shows_literally(tmp_path):
    """tests.ui calabel_58 ``$(NAME)`` with no NAME given shows ``$(NAME)``, not a blank label."""
    wire = _convert(tmp_path, _widget("caLabel", _str("text", "$(NAME)"), geom=_geom(140, 85, 90, 28)))
    (node,) = wire["root"]["children"]
    assert node["props"]["text"] == "$(NAME)"
    assert wire.get("macros", []) == []


def test_label_macro_with_default_stays_ir_form(tmp_path):
    node = _child(tmp_path, _widget("caLabel", _str("text", "$(NAME=abc)")))
    assert node["props"]["text"] == "${NAME=abc}"


@pytest.mark.parametrize(
    ("label", "w", "h"),
    [("TextLabel", 47, 13), ("default", 41, 17), ("visibility:", 47, 13), ("Double String Transport", 121, 16)],
)
def test_qlabel_without_font_uses_one_qt_default_size(tmp_path, label, w, h):
    """A QLabel without a font draws in Qt's one application font whatever its box (Qt does
    not scale a QLabel; caqtdm_lib.cpp:10386 rescales only on window resize), so siblings match."""
    node = _child(tmp_path, _widget("QLabel", _str("text", label), geom=_geom(0, 0, w, h)))
    assert node["props"]["fontSize"] == text.QT_DEFAULT_FONT_PX


def test_qlabel_too_small_for_its_text_warns_clipped(tmp_path):
    node = _child(tmp_path, _widget("QLabel", _str("text", "visibilityCalc:"), geom=_geom(0, 0, 40, 13), name="l"))
    assert node["props"]["fontSize"] == text.QT_DEFAULT_FONT_PX
    assert any("l:" in w and "clipped" in w for w in node["warnings"])


def test_qlabel_with_room_keeps_qt_default_size(tmp_path):
    node = _child(tmp_path, _widget("QLabel", _str("text", "ok"), geom=_geom(0, 0, 200, 40)))
    assert node["props"]["fontSize"] == text.QT_DEFAULT_FONT_PX


def test_qlabel_with_designer_font_keeps_it(tmp_path):
    font = '<property name="font"><font><pointsize>12</pointsize></font></property>'
    node = _child(tmp_path, _widget("QLabel", _str("text", "a long text in a box") + font, geom=_geom(0, 0, 30, 10)))
    assert node["props"]["fontSize"] == 16


@pytest.mark.parametrize(
    ("props", "sample"),
    [
        ("", "00.00"),
        (_enum("precisionMode", "caLineEdit::User") + _num("precision", 8), "00.00000000"),
        (_enum("precisionMode", "caLineEdit::User") + _num("precision", 0), "00"),
        (_enum("formatType", "caLineEdit::exponential"), "00.00e+00"),
        (_bool("unitsEnabled", True), "00.00 000"),
    ],
)
def test_readout_font_fits_a_sample_value(tmp_path, props, sample):
    """caLineEdit (fontScaleMode WidthAndHeight by default, calineedit.cpp:119) shrinks its font to the
    value; the converter fits a sample of the value's width, so a 31x20 "60…" readout gets a smaller font."""
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + STATIC + props, geom=_geom(0, 0, 100, 20)))
    assert node["props"]["fontSize"] == fitted_font_px(None, 100, 20, sample, mono=True)


def test_narrow_readout_is_smaller_than_the_height_rule(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + STATIC, geom=_geom(0, 0, 31, 20)))
    assert node["props"]["fontSize"] < fitted_font_px("Height", 31, 20, None)


def test_rich_to_plain_drops_head_and_keeps_empty_paragraph():
    assert text.rich_to_plain("<html><head><style>p {}</style></head><body><p>a</p><p><br/></p><p>b</p>") == "a\n\nb"


def test_qt_text_classes_are_not_caqtdm_classes():
    from pydmconverter.caqtdm.classes import CAQTDM_CLASSES

    assert text.QT_TEXT_CLASSES == {"QLabel", "QTextEdit", "QTextBrowser", "QLineEdit"}
    assert not text.QT_TEXT_CLASSES & CAQTDM_CLASSES


# --------------------------------------------------------------------------
# Precision, formats, borders and alignment as caQtDM draws them
# --------------------------------------------------------------------------
USER_PREC = _enum("precisionMode", "caLineEdit::User")


def test_user_precision_without_precision_is_zero(tmp_path):
    """precisionMode User with no precision shows no decimals ("55", not "55.20"): caQtDM's
    precision defaults to 0 (calineedit.cpp ctor setPrecision(0)) and Designer omits it (MAIN calineedit_98)."""
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + USER_PREC))
    assert node["props"]["precision"] == 0
    assert node["props"]["precisionFromPV"] is False


def _user_format(fmt: str) -> str:
    return _enum("formatType", "caLineEdit::FormatType::user_defined_format") + _str("formatString", fmt)


@pytest.mark.parametrize("fmt", ["0x%04x", "Data:%f", "%.3E", "%.3e", "%5.2lf mm", "100%% %d", "%llu"])
def test_format_string_is_the_template(tmp_path, fmt):
    """A user_defined_format string with one printf conversion (calineedit.cpp:432-435, 546-561)
    is the formatTemplate as written: tests.ui calineedit_27 0x%04x keeps its lower-case padded hex, 'Data:%f' its
    text, '%.3E' its upper-case E. Nothing is warned."""
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + _user_format(fmt) + USER_PREC_4, name="le"))
    assert node["props"]["formatTemplate"] == fmt
    assert "format" not in node["props"] and "precision" not in node["props"]
    assert not any("format" in w for w in node.get("warnings", []))


@pytest.mark.parametrize("fmt", ["%s and %s", "plain", "%f %f", "%F", "%a", ""])
def test_format_string_the_template_cannot_take_is_warned(tmp_path, fmt):
    body = _widget("caLineEdit", _str("channel", "X") + _user_format(fmt), name="le")
    node = _child(tmp_path, body)
    assert "format" not in node["props"] and "formatTemplate" not in node["props"]
    assert any("le:" in w and "formatString" in w for w in node["warnings"])
    assert "formatString" in _lower(body).dropped_props


def test_line_draw_defaults_to_centre_alignment(tmp_path):
    """caLineDraw centres its text by default (calinedraw.cpp:74 m_Alignment = Center)."""
    node = _child(tmp_path, _widget("caLineDraw", _str("channel", "X")))
    assert node["props"]["align"] == "center"


@pytest.mark.parametrize("cls", ["caLabel", "caLabelVertical"])
def test_label_border_is_the_outline(tmp_path, cls):
    """A caLabel borderWidth draws a solid border in borderColor (calabel.cpp:71; caLabelVertical
    calabelvertical.cpp:138-140): the resting outline."""
    props = _str("text", "a") + _num("borderWidth", 2) + _color("borderColor", 0, 0, 255)
    node = _child(tmp_path, _widget(cls, props, name="lab"))
    assert node["props"]["outlineWidth"] == 2
    assert node["props"]["outlineColor"] == "#0000ff"
    assert "outlineStyle" not in node["props"]
    assert not any("border" in w for w in node.get("warnings", []))


def test_label_border_without_colour_is_black(tmp_path):
    node = _child(tmp_path, _widget("caLabel", _str("text", "a") + _num("borderWidth", 1)))
    assert node["props"]["outlineColor"] == "#000000"


def test_label_border_in_default_mode_is_not_drawn(tmp_path):
    """caLabel's colMode Default clears its stylesheet, border included (calabel.cpp:59-66)."""
    props = _str("text", "a") + _num("borderWidth", 2) + _enum("colMode", "caLabel::Default")
    node = _child(tmp_path, _widget("caLabel", props))
    assert "outlineWidth" not in node["props"]


def test_readout_frame_is_an_outset_outline(tmp_path):
    """caLineEdit framePresent with frameLineWidth draws an outset border in frameColor
    (calineedit.cpp:170-177): the resting outline with outlineStyle outset."""
    props = (
        _str("channel", "X") + _bool("framePresent", True) + _num("frameLineWidth", 2) + _color("frameColor", 255, 0, 0)
    )
    body = _widget("caLineEdit", props, name="le")
    node = _child(tmp_path, body)
    assert (node["props"]["outlineWidth"], node["props"]["outlineColor"]) == (2, "#ff0000")
    assert node["props"]["outlineStyle"] == "outset"
    assert not any("frame" in w for w in node.get("warnings", []))
    assert not {"framePresent", "frameLineWidth", "frameColor"} & set(_lower(body).dropped_props)


@pytest.mark.parametrize(("cls", "colour"), [("caLineDraw", "#000000"), ("caMultiLineString", "#a0a0a4")])
def test_other_readout_frames_are_solid_in_the_class_colour(tmp_path, cls, colour):
    """caLineDraw (calinedraw.cpp:68) and caMultiLineString (camultilinestring.cpp:73, 123) draw a solid frame,
    black and grey when the .ui sets no frameColor."""
    props = _str("channel", "X") + _bool("framePresent", True) + _num("frameLineWidth", 3)
    node = _child(tmp_path, _widget(cls, props))
    assert (node["props"]["outlineWidth"], node["props"]["outlineColor"]) == (3, colour)
    assert "outlineStyle" not in node["props"]


@pytest.mark.parametrize(
    "props", [_bool("framePresent", False) + _num("frameLineWidth", 2), _bool("framePresent", True)]
)
def test_readout_frame_absent_or_zero_width_draws_no_outline(tmp_path, props):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + props))
    assert not {"outlineWidth", "outlineColor", "outlineStyle"} & set(node["props"])


def test_line_edit_without_channel_shows_its_text_and_warns_builtin(tmp_path):
    """tests.ui calineedit_36 has no channel and text $(CAQTDM_INTERNAL_HOSTNAME); the text is
    carried and the built-in is warned by name."""
    node = _child(tmp_path, _widget("caLineEdit", _str("text", "$(CAQTDM_INTERNAL_HOSTNAME)"), name="le"))
    assert node["props"]["text"] == "$(CAQTDM_INTERNAL_HOSTNAME)"
    assert any("CAQTDM_INTERNAL_HOSTNAME" in w and "host name" in w for w in node["warnings"])


def test_alarm_mode_with_only_max_value_alarms(tmp_path):
    """Alarm_Static with limitsMode User and only maxValue set still alarms: caQtDM's minValue
    defaults to 0 (calineedit.cpp ctor setMinValue(0.0)), so the foreground gets the alarm rule."""
    props = (
        _str("channel", "X")
        + _enum("colorMode", "caLineEdit::Alarm_Static")
        + _enum("limitsMode", "caLineEdit::User")
        + '<property name="maxValue"><double>2.0</double></property>'
    )
    node = _child(tmp_path, _widget("caLineEdit", props, name="le"))
    assert not any("not both numbers" in w for w in node.get("warnings", []))
    rule = next(r for r in node["rules"] if r["targetProperty"] == "foregroundColor")
    assert any("> 2" in c["expression"] for c in rule["conditions"])


def test_multiline_string_font_fits_content(tmp_path):
    """caMultiLineString scales to its (multi-line) content, not the 81 px height (65 px)."""
    node = _child(tmp_path, _widget("caMultiLineString", _str("channel", "X"), geom=_geom(0, 0, 100, 81)))
    assert node["props"]["fontSize"] < 30


def _browser(source: str) -> str:
    return _widget(
        "QTextBrowser",
        f'<property name="source"><url><string>{source}</string></url></property>',
        geom=_geom(0, 0, 200, 100),
        name="tb",
    )


def test_text_browser_source_is_read_beside_the_ui(tmp_path):
    """tests.ui textBrowser source file:///afs/.../acmText.txt (the file sits beside tests.ui):
    Qt loads it into the browser; it is read by its name from the display's directory, with a warning."""
    (tmp_path / "acmText.txt").write_text("hello browser", encoding="utf-8")
    node = _child(tmp_path, _browser("file:///afs/site/acmText.txt"))
    assert node["props"]["text"] == "hello browser"
    assert any("tb:" in w and "acmText.txt" in w for w in node["warnings"])


def test_text_browser_missing_source_is_warned(tmp_path):
    node = _child(tmp_path, _browser("missing.txt"))
    assert node["props"]["text"] == ""
    assert any("tb:" in w and "not found" in w for w in node["warnings"])


# --------------------------------------------------------------------------
# Readout faces, rich text files, exponent formats and caLineDraw


def test_precision_nine_readout_font_fits_every_digit(tmp_path):
    """MAIN Format calineedit precision 9, 100x20, "56.565676…": caLineEdit draws in its own monospace face
    (calineedit.cpp:54-66, QFont("Lucida Sans Typewriter") else "Monospace") and shrinks it to the value
    (fontScaleMode WidthAndHeight, calineedit.cpp:119). The fit is measured in that face, so all 12 characters of
    the precision-9 value fit the box's text space at the fitted size."""
    props = _str("channel", "X") + STATIC + _enum("precisionMode", "caLineEdit::User") + _num("precision", 9)
    node = _child(tmp_path, _widget("caLineEdit", props, geom=_geom(0, 0, 100, 20)))
    px = node["props"]["fontSize"]
    assert px == 13
    assert text_em("56.565676336", mono=True) * px <= 100 - 4
    assert px >= FLOOR_FONT_PX


def test_readout_with_a_proportional_designer_font_is_measured_proportionally(tmp_path):
    """A .ui font naming a proportional family replaces the class's monospace face (Qt's setFont)."""
    font = '<property name="font"><font><family>Arial</family></font></property>'
    props = _str("channel", "X") + _enum("precisionMode", "caLineEdit::User") + _num("precision", 9) + font
    node = _child(tmp_path, _widget("caLineEdit", props, geom=_geom(0, 0, 100, 20)))
    assert node["props"]["fontSize"] == fitted_font_px(None, 100, 20, "00.000000000")


def test_height_mode_label_wider_than_its_box_is_warned_clipped(tmp_path):
    """MAIN caLabel_281 "set TEST-LT-MODE", 91x16: its .ui sets fontScaleMode Height, which fits the
    height only (fontscalingwidget.cpp, d_scaleMode 1 never checks the width), so caQtDM clips it too. The
    font stays the height fit and the clipping is warned as caQtDM's."""
    props = _str("text", "set TEST-LT-MODE") + _enum("fontScaleMode", "ESimpleLabel::Height")
    node = _child(tmp_path, _widget("caLabel", props, geom=_geom(0, 0, 91, 16), name="caLabel_281"))
    assert node["props"]["fontSize"] == fitted_font_px("Height", 91, 16, "set TEST-LT-MODE")
    assert any(
        w.startswith("caLabel_281: fontScaleMode Height") and "clipped, as in caQtDM" in w for w in node["warnings"]
    )


def test_height_mode_label_that_fits_is_not_warned(tmp_path):
    props = _str("text", "ok") + _enum("fontScaleMode", "ESimpleLabel::Height")
    node = _child(tmp_path, _widget("caLabel", props, geom=_geom(0, 0, 91, 16)))
    assert not any("fontScaleMode Height" in w for w in node.get("warnings", []))


def test_designer_textlabel_is_clipped_as_in_qt(tmp_path):
    """recursive_bad QLabel "TextLabel", 47x13: a plain QLabel never scales (only caQtDM classes
    do, fontscalingwidget.cpp), so at Qt's default font it is clipped in caQtDM as well; the warning says so."""
    node = _child(tmp_path, _widget("QLabel", _str("text", "TextLabel"), geom=_geom(0, 0, 47, 13), name="label"))
    assert node["props"]["text"] == "TextLabel"
    assert any(w.startswith("label:") and "clipped, as in Qt" in w for w in node["warnings"])


@pytest.mark.parametrize(
    ("value", "rich"),
    [
        ("hello read by Qt. <br>\nnext", True),  # acmText.txt: the first '<' of line one opens <br>
        ("  <p>para</p>", True),
        ("<!DOCTYPE HTML><html></html>", True),
        ("&lt;b&gt; shown", True),  # Qt's "desperate attempt" rule
        ("first line\n<br> on line two", False),
        ("a < b", False),
        ("<unknown>tag", False),
        ("plain", False),
    ],
)
def test_is_rich_text_follows_qt_might_be_rich_text(value, rich):
    """Qt::mightBeRichText (qtextdocument.cpp) looks at the first '<' of the first line, not only at the start."""
    assert text.is_rich_text(value) is rich


def test_text_browser_source_with_br_shows_line_breaks(tmp_path):
    """tests textBrowser, acmText.txt: QTextBrowser::setSource loads the file and sets it as HTML when
    Qt::mightBeRichText says so; the first line has a <br>, so the <br>s are line breaks and the file's own
    newlines are spaces. No tag shows; nothing but line breaks is formatting, so nothing is warned dropped."""
    (tmp_path / "acmText.txt").write_text(
        "hello everybody, read by Qt. <br>\nyou may use macros <br>\nThe file is watched <br>\n", encoding="utf-8"
    )
    node = _child(
        tmp_path,
        _widget(
            "QTextBrowser",
            '<property name="source"><url><string>acmText.txt</string></url></property>',
            geom=_geom(0, 0, 400, 141),
            name="tb",
        ),
    )
    assert node["props"]["text"] == "hello everybody, read by Qt.\nyou may use macros\nThe file is watched"
    assert "<br>" not in node["props"]["text"]
    assert not any("rich text formatting" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(
    ("ca_format", "ir_format"),
    [("exponential", "exponential"), ("engr_notation", "engineering"), ("compact", "compact")],
)
def test_exponent_formats_map_to_the_ir_formats(tmp_path, ca_format, ir_format):
    """caQtDM's exponent formats (calineedit.h:124-125) map to the IR formats of the same name."""
    props = _str("channel", "X") + _enum("formatType", f"caLineEdit::{ca_format}")
    node = _child(tmp_path, _widget("caLineEdit", props, name="ex"))
    assert node["props"]["format"] == ir_format
    assert node["props"]["exponentForm"] == "printf"


def test_decimal_readout_has_no_exponent_warning(tmp_path):
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X"), name="d"))
    assert not any("exponent" in w for w in node.get("warnings", []))
    assert "exponentForm" not in node["props"]


@pytest.mark.parametrize(
    ("cls", "background"),
    [("caLineDraw", "#ffffff00"), ("caLineEdit", "#a0a0a4"), ("caMultiLineString", "#a0a0a4")],
)
def test_static_readout_without_colours_takes_the_class_defaults(tmp_path, cls, background):
    """tests caLineDraw w-313, Static, no colours in the .ui: in Static mode a readout draws its own colour
    properties, and Designer omits them when they are the class defaults: caLineDraw QColor(255,255,255,0),
    transparent (calinedraw.cpp:64), caLineEdit/caMultiLineString Qt::gray (calineedit.cpp:81,
    camultilinestring.cpp:69); text black. So those defaults are carried, never the target's opaque field."""
    mode = _enum("colorMode", f"{cls}::colMode::Static" if cls == "caLineDraw" else f"{cls}::Static")
    node = _child(tmp_path, _widget(cls, _str("channel", "X") + mode))
    assert node["props"]["backgroundColor"] == background
    assert node["props"]["foregroundColor"] == "#000000"


def test_default_mode_readout_takes_no_class_colours(tmp_path):
    """Default mode takes the stylesheet/palette colours (calinedraw.cpp:145-147, the palette step), never the
    class's static transparent default."""
    node = _child(tmp_path, _widget("caLineDraw", _str("channel", "X")))
    assert node["props"].get("backgroundColor") != "#ffffff00"


# --------------------------------------------------------------------------
# Warnings true against the contract viewer


@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw", "caMultiLineString"])
def test_readout_monospace_face_is_fixed_width(tmp_path, cls):
    """caQtDM draws its readouts in QFont("Lucida Sans Typewriter"), else "Monospace" with the
    TypeWriter hint (calineedit.cpp:54-66, calinedraw.cpp:47-59, camultilinestring.cpp:46-58): fontFace fixed-width.
    The screen names a role, never a family, and nothing is warned."""
    node = _child(tmp_path, _widget(cls, _str("channel", "X"), name="r"))
    assert node["props"]["fontFace"] == "fixed-width"
    assert "fontFamily" not in node["props"]
    assert not any("face" in w for w in node.get("warnings", []))


def _font_prop(family: str) -> str:
    return f'<property name="font"><font><family>{family}</family><pointsize>10</pointsize></font></property>'


def test_readout_named_face(tmp_path):
    """A .ui font family replaces the constructor's face (calineedit.cpp:54-66). A monospace one (MAIN
    calineedit_56, Lucida Sans Typewriter) is fixed-width; a proportional one the viewer does not draw is lost and
    warned by name."""
    node = _child(
        tmp_path, _widget("caLineEdit", _str("channel", "X") + _font_prop("Lucida Sans Typewriter"), name="n")
    )
    assert node["props"]["fontFace"] == "fixed-width"
    assert not any("face" in w for w in node.get("warnings", []))
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + _font_prop("Utopia"), name="u"))
    assert "fontFace" not in node["props"]
    assert (
        "u: caQtDM draws this readout in the Utopia face; pv-label names no font family, so it is drawn in the"
        " screen's sans face"
    ) in node["warnings"]


def test_readout_in_the_screen_face_is_not_warned(tmp_path):
    """A readout whose .ui names the viewer's own face (Liberation Sans, or metric-compatible Arial) loses nothing."""
    node = _child(tmp_path, _widget("caLineEdit", _str("channel", "X") + _font_prop("Arial"), name="a"))
    assert "fontFace" not in node["props"]
    assert not any("font family" in w for w in node.get("warnings", []))


def test_multilinestring_draws_from_the_top(tmp_path):
    """caMultiLineString is a QPlainTextEdit (camultilinestring.h:33) and draws from the top:
    verticalAlign top. Only that class states it."""
    node = _child(tmp_path, _widget("caMultiLineString", _str("channel", "X"), name="m"))
    assert node["props"]["verticalAlign"] == "top"
    assert not any("top" in w for w in node.get("warnings", []))
    line = _child(tmp_path, _widget("caLineEdit", _str("channel", "X"), name="l"))
    assert "verticalAlign" not in line["props"]


@pytest.mark.parametrize(
    ("label", "w", "h"),
    [
        ("Level1", 59, 16),
        ("1A", 59, 16),
        ("send 1", 51, 17),
        ("static", 41, 17),
        ("QFrame can also be used for grouping", 266, 17),
    ],
)
def test_qlabel_that_renders_whole_is_not_warned_clipped(tmp_path, label, w, h):
    """A QLabel has no margin and centres its one line (Qt QLabel, alignment
    AlignLeft|AlignVCenter); the viewer's text-label draws it with no inset. A 13px line in a 16-17px box, or
    "Level1" (38 px) in 59 px, shows whole, so no clip warning."""
    node = _child(tmp_path, _widget("QLabel", _str("text", label), geom=_geom(0, 0, w, h), name="q"))
    assert node["props"]["fontSize"] == 13
    assert not any("does not fit its box" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(("label", "w", "h"), [("visibilityCalc:", 66, 16), ("TextLabel", 47, 13)])
def test_qlabel_wider_than_its_box_is_still_warned(tmp_path, label, w, h):
    """ "visibilityCalc:" (MAIN w-227) is 77 px at 13px in a 66 px box, and "TextLabel" (recursive_bad) 57 px
    in 47: cut in the viewer and in Qt, which does not scale a QLabel. The warning stays true."""
    node = _child(tmp_path, _widget("QLabel", _str("text", label), geom=_geom(0, 0, w, h), name="q"))
    assert "q: the text does not fit its box at the 13px font; it is clipped, as in Qt" in node["warnings"]


def test_qlabel_font_taller_than_its_box_cuts_only_descenders(tmp_path):
    """macrotest label..label_4, w-015/023/034/040: a 20px font in a 15px box. The viewer centres
    the 20px line box and clips at the box, so the line box is cut but the glyphs of "A345" and "not resolved Macro
    !!!!!!" (capitals reach 0.73 em above the baseline, no descender) show whole: no warning. A text with a
    descender ("Apply") does lose the foot of its p and y, and still warns."""
    font = '<property name="font"><font><pointsize>15</pointsize></font></property>'
    for text_ in ("A345", "not resolved Macro !!!!!!"):
        node = _child(tmp_path, _widget("QLabel", _str("text", text_) + font, geom=_geom(0, 0, 416, 15), name="q"))
        assert node["props"]["fontSize"] == 20
        assert not any("does not fit its box" in w for w in node.get("warnings", []))
    node = _child(tmp_path, _widget("QLabel", _str("text", "Apply") + font, geom=_geom(0, 0, 416, 15), name="q"))
    assert "q: the text does not fit its box at the 20px font; it is clipped, as in Qt" in node["warnings"]


# --- Exponent, caTextEntry face, clip warnings judged as the viewer draws ---


def test_exponential_format_is_printf(tmp_path):
    """caQtDM prints exponential with "%.Nle" (calineedit.cpp:404-405), 6.32e+01: exponentForm
    printf, and no exponent warning."""
    props = _str("channel", "X") + _enum("formatType", "caLineEdit::exponential")
    node = _child(tmp_path, _widget("caLineEdit", props, name="e"))
    assert node["props"]["format"] == "exponential"
    assert node["props"]["exponentForm"] == "printf"
    assert not any("exponent" in w or "Phoebus" in w for w in node.get("warnings", []))


def test_negative_precision_exponential_is_printf(tmp_path):
    """A negative User precision with the decimal format prints "%.{-p}le" (calineedit.cpp:397)."""
    props = _str("channel", "X") + _enum("precisionMode", "caLineEdit::User") + _num("precision", -3)
    node = _child(tmp_path, _widget("caLineEdit", props, name="e"))
    assert node["props"]["format"] == "exponential"
    assert node["props"]["precision"] == 3
    assert node["props"]["exponentForm"] == "printf"
    assert not any("exponent" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(
    ("cls", "ca_format"), [("caLineEdit", "engr_notation"), ("caLineDraw", "engr_notation"), ("caLineEdit", "compact")]
)
def test_engineering_and_compact_are_printf_and_silent(tmp_path, cls, ca_format):
    """Under exponentForm printf the viewer writes caQtDM's engineering mantissa (calineedit.cpp:447-525) and
    compact's zero as a decimal (calineedit.cpp:537-542), so the differences once warned are gone."""
    props = _str("channel", "X") + _enum("formatType", f"{cls}::{ca_format}")
    node = _child(tmp_path, _widget(cls, props, name="en"))
    assert node["props"]["exponentForm"] == "printf"
    assert not any("caQtDM's" in w and ("engineering" in w or "compact" in w) for w in node.get("warnings", []))


def test_text_entry_monospace_face_is_fixed_width(tmp_path):
    """caTextEntry is a caLineEdit (catextentry.h:38) and draws in its monospace face
    (calineedit.cpp:54-66): fontFace fixed-width, nothing warned."""
    node = _child(tmp_path, _widget("caTextEntry", _str("channel", "X"), name="te"))
    assert node["type"] == "pv-text-input"
    assert node["props"]["fontFace"] == "fixed-width"
    assert not any("face" in w for w in node.get("warnings", []))


def test_text_entry_in_the_screen_face_is_not_warned(tmp_path):
    """A caTextEntry whose .ui names the viewer's own face loses nothing, as for a readout."""
    font = '<property name="font"><font><family>Arial</family></font></property>'
    node = _child(tmp_path, _widget("caTextEntry", _str("channel", "X") + font, name="te"))
    assert "fontFace" not in node["props"]
    assert not any("font family" in w for w in node.get("warnings", []))


@pytest.mark.parametrize(
    ("name", "label", "w", "h"),
    [
        ("caLabel_334", "TRIGGERCOUNT.SCAN", 126, 16),  # MAIN w-365: 122 px of text in 126
        ("caLabel_92", "used for auto Test...", 136, 20),  # MAIN w-107: 132 px in 136
        ("caLabel_87", "set Val:", 51, 20),  # MAIN w-108
        ("caLabel_177", "caCircularGauge", 86, 16),  # MAIN w-077
        ("caLabel_85", "loop:\nLOPR - HOPR", 81, 31),  # MAIN w-092, two lines
    ],
)
def test_height_mode_label_that_renders_whole_is_not_warned(tmp_path, name, label, w, h):
    """The 11 Height-mode caLabels on MAIN render whole in the viewer. caQtDM's Height fit
    (fontscalingwidget.cpp mode 1) ignores the width and keeps a 2 px border, but the viewer draws the emitted size
    with no inset and no font fit (text-label, edm profile textInset 0), so it is the viewer's box the text is
    measured against: "TRIGGERCOUNT.SCAN" is 122 px at 11px in a 126 px box, and shows whole."""
    props = _str("text", label) + _enum("fontScaleMode", "ESimpleLabel::Height")
    node = _child(tmp_path, _widget("caLabel", props, geom=_geom(0, 0, w, h), name=name))
    assert node["props"]["fontSize"] == fitted_font_px("Height", w, h, label)
    assert not any("clipped" in x or "is cut" in x for x in node.get("warnings", []))


def test_height_mode_label_really_cut_still_warns(tmp_path):
    """MAIN caLabel_281 "set TEST-LT-MODE" is 101 px at 11px in a 91 px box: cut in the viewer (and in
    caQtDM), so its warning stays."""
    props = _str("text", "set TEST-LT-MODE") + _enum("fontScaleMode", "ESimpleLabel::Height")
    node = _child(tmp_path, _widget("caLabel", props, geom=_geom(0, 0, 91, 16), name="caLabel_281"))
    assert text.HEIGHT_CLIPPED_WARNING.format(widget="caLabel_281", px=node["props"]["fontSize"]) in node["warnings"]


def test_readout_floor_warning_is_conditional(tmp_path):
    """The value comes from the channel, so the converter fits a stand-in. caQtDM would shrink the font
    further for a long value; the viewer shrinks it to 6px at the least. The warning says what happens to a value
    too large for the box, never that the text is clipped."""
    props = _str("channel", "X") + _bool("unitsEnabled", True)
    node = _child(tmp_path, _widget("caLineDraw", props, geom=_geom(0, 0, 25, 100), name="ld"))
    assert node["props"]["fontSize"] == FLOOR_FONT_PX
    assert text.READOUT_FLOOR_WARNING.format(widget="ld", start=FLOOR_FONT_PX, floor=6) in node["warnings"]
    assert "shrinks the font to 6px at the least" in text.READOUT_FLOOR_WARNING.format(widget="ld", start=8, floor=6)
    assert node["props"]["fitText"] is True
    assert not any("clipped" in w for w in node["warnings"])


def test_readout_with_a_font_fitted_to_its_height_stays_at_the_floor(tmp_path):
    """``Height`` states no ``fitText``, so the viewer draws the value at the emitted 8px and never smaller."""
    props = _str("channel", "X") + _enum("fontScaleMode", "caLineDraw::Height")
    node = _child(tmp_path, _widget("caLineDraw", props, geom=_geom(0, 0, 80, 8), name="ld"))
    assert node["props"]["fontSize"] == FLOOR_FONT_PX
    assert "fitText" not in node["props"]
    assert text.READOUT_HEIGHT_FLOOR_WARNING.format(widget="ld", floor=FLOOR_FONT_PX) in node["warnings"]
    assert not any("at the least" in w for w in node["warnings"])


def test_static_text_at_the_floor_warns_only_when_cut(tmp_path):
    """A static caLabel whose fit needs less than 8px is drawn at 8px. It warns only where its glyphs
    are really cut at that size: "Tiny" in a 40x4 box loses the top of its capital, "ok" in a 100x8 box shows whole."""
    cut = _child(tmp_path, _widget("caLabel", _str("text", "Tiny"), geom=_geom(0, 0, 40, 4), name="t"))
    assert cut["props"]["fontSize"] == FLOOR_FONT_PX
    assert text.CLIPPED_WARNING.format(widget="t", floor=FLOOR_FONT_PX) in cut["warnings"]
    whole = _child(tmp_path, _widget("caLabel", _str("text", "ok"), geom=_geom(0, 0, 100, 8), name="o"))
    assert whole["props"]["fontSize"] == FLOOR_FONT_PX
    assert not any("is cut" in w or "clipped" in w for w in whole.get("warnings", []))


@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw", "caMultiLineString"])
@pytest.mark.parametrize(
    ("mode", "fits"),
    [(None, True), ("WidthAndHeight", True), ("Height", False), ("None", False)],
)
def test_readout_fits_text_for_width_and_height(tmp_path, cls, mode, fits):
    """A readout pv-label states fitText for fontScaleMode WidthAndHeight, the mode a .ui
    leaves out (calineedit.cpp:119), so the viewer shrinks the real value until it fits."""
    props = _str("channel", "X:VAL")
    if mode is not None:
        props += _enum("fontScaleMode", f"{cls}::{mode}")
    node = _child(tmp_path, _widget(cls, props))
    assert node["type"] == "pv-label"
    assert node["props"].get("fitText", False) is fits
