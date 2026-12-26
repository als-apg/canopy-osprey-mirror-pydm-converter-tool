"""Tests for the caQtDM misc-display lowerers (:mod:`pydmconverter.caqtdm.widgets.misc_displays`).

Rules (caQtDM source at commit bf3df34):

- caClock -> ``analog-clock``: ``timeType`` -> ``timeSource``, ``updateRate`` Fast -> ``fastUpdate``,
  ``baseColor`` (Qt::gray default), ``scaleColor`` only with ``scaleDefaultColor`` false, ``colorMode``
  Alarm -> ``alarmSensitive``;
- caBitnames -> ``pv-byte-led``: ``pv`` = channelValue, ``labelsChannel`` = channelEnum, start/end bit
  clamped as caQtDM's setters clamp them, one square vertical column, blue/gray defaults;
- caMimeDisplay -> ``regular-button``: one action per caRowColMenu entry (lists default to "1;2"),
  ``open_webpage`` for http(s), ``open_file`` otherwise (warned per entry), a menu for two or more.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import misc_displays
from pydmconverter.caqtdm.widgets.misc_displays import (
    MIME_FILE_WARNING,
    MIME_ICON,
    MIME_STACKING_WARNING,
    bit_range,
)
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import (
    boolean as _bool,
    color as _color,
    enum as _enum,
    geom as _geom,
    number as _num,
    string as _str,
)


def _widget(cls: str, *props: str, name: str = "w", geom: str = _geom(10, 20, 170, 25)) -> str:
    return f'<widget class="{cls}" name="{name}">{geom}{"".join(props)}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 1200, 600)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _nodes(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found.extend(_nodes(child))
    return found


def _only(wire: dict, type_: str) -> dict:
    (node,) = [n for n in _nodes(wire["root"]) if n.get("type") == type_]
    return node


# --------------------------------------------------------------------------
# caClock
# --------------------------------------------------------------------------
def test_tests_ui_caclock_with_base_colour_and_alarm_mode(tmp_path):
    """tests.ui caclock_2 (caQtDM_Tests/tests.ui:13374-13392): default time type, blue base, Alarm mode."""
    body = _widget(
        "caClock",
        _color("baseColor", 0, 0, 255),
        _enum("colorMode", "caClock::colMode::Alarm"),
        name="caclock_2",
        geom=_geom(410, 33, 250, 250),
    )
    node = _only(_convert(tmp_path, body), "analog-clock")
    assert node["props"] == {"timeSource": "local", "baseColor": "#0000ff", "alarmSensitive": True}
    assert node["geometry"] == {"x": 410, "y": 33, "width": 250, "height": 250}


@pytest.mark.parametrize(
    ("value", "source"),
    [("caClock::TimeType::InternalTime", "local"), ("caClock::TimeType::ReceiveTime", "receive"), (None, "local")],
)
def test_clock_time_type_is_the_time_source(tmp_path, value, source):
    props = [_str("channel", "SR:TIME")]
    if value is not None:
        props.append(_enum("timeType", value))
    node = _only(_convert(tmp_path, _widget("caClock", *props)), "analog-clock")
    assert node["props"]["timeSource"] == source
    assert node["props"]["pv"] == "SR:TIME"


def test_clock_fast_update_and_defaults(tmp_path):
    node = _only(
        _convert(tmp_path, _widget("caClock", _enum("updateRate", "caClock::UpdateRate::Fast"))), "analog-clock"
    )
    assert node["props"]["fastUpdate"] is True
    # Qt::gray where the .ui sets no base colour (caclock.cpp:50); Static mode states nothing.
    assert node["props"]["baseColor"] == "#a0a0a4"
    assert "alarmSensitive" not in node["props"]
    assert "pv" not in node["props"]

    node = _only(
        _convert(tmp_path, _widget("caClock", _enum("updateRate", "caClock::UpdateRate::Normal"))), "analog-clock"
    )
    assert "fastUpdate" not in node["props"]


def test_clock_scale_colour_only_without_the_default_scale_colour(tmp_path):
    ignored = _only(_convert(tmp_path, _widget("caClock", _color("scaleColor", 255, 0, 0))), "analog-clock")
    assert "scaleColor" not in ignored["props"]
    drawn = _only(
        _convert(tmp_path, _widget("caClock", _bool("scaleDefaultColor", False), _color("scaleColor", 255, 0, 0))),
        "analog-clock",
    )
    assert drawn["props"]["scaleColor"] == "#ff0000"


# --------------------------------------------------------------------------
# caBitnames
# --------------------------------------------------------------------------
def test_tests_ui_cabitnames(tmp_path):
    """tests.ui cabitnames (caQtDM_Tests/tests.ui:11247-11290)."""
    body = _widget(
        "caBitnames",
        _str("channelEnum", "ACM:TEST:MBBO"),
        _str("channelValue", "ACM:COUNT:1"),
        _num("endBit", 2),
        _color("foreground", 85, 255, 255),
        _color("background", 184, 214, 236),
        _enum("alignment", "EFlag::alignmentHor::center"),
        name="cabitnames",
        geom=_geom(470, 220, 110, 89),
    )
    node = _only(_convert(tmp_path, body), "pv-byte-led")
    props = node["props"]
    assert props["labelsChannel"] == "ACM:TEST:MBBO"
    assert props["pv"] == "ACM:COUNT:1"
    assert props["square"] is True
    assert (props["shift"], props["numBits"]) == (0, 3)
    assert props["orientation"] == "vertical"
    assert (props["onColor"], props["offColor"]) == ("#55ffff", "#b8d6ec")
    # Each bit a sunken panel (eflag.cpp:141-147), its text centred (EFlag::alignmentHor, eflag.cpp:392-402).
    assert (props["cellStyle"], props["labelAlignment"]) == ("sunken", "center")
    screen = parse_caqtdm_ui(tmp_path / "screen.ui")
    widget = screen.root.children[0]
    lowered = misc_displays.LOWERERS["caBitnames"](widget, Context(screen=screen))
    assert "alignment" not in lowered.dropped_props


@pytest.mark.parametrize(
    ("alignment", "expected"), [(None, "left"), ("left", "left"), ("right", "right"), ("center", "center")]
)
def test_bitnames_label_alignment_defaults_to_left(tmp_path, alignment, expected):
    """cabitnames.cpp:39: left where the .ui omits ``alignment``."""
    props = [_str("channelValue", "A:B")]
    if alignment is not None:
        props.append(_enum("alignment", f"EFlag::alignmentHor::{alignment}"))
    node = _only(_convert(tmp_path, _widget("caBitnames", *props)), "pv-byte-led")
    assert (node["props"]["cellStyle"], node["props"]["labelAlignment"]) == ("sunken", expected)


def test_bitnames_defaults_are_sixteen_blue_on_gray_bits(tmp_path):
    node = _only(_convert(tmp_path, _widget("caBitnames", _str("channelValue", "A:B"))), "pv-byte-led")
    props = node["props"]
    assert (props["shift"], props["numBits"]) == (0, 16)
    assert (props["onColor"], props["offColor"]) == ("#0000ff", "#a0a0a4")
    assert "labelsChannel" not in props


def test_bitnames_twenty_bit_range_is_clamped_to_bits_0_to_15(tmp_path):
    body = _widget("caBitnames", _str("channelValue", "A:B"), _num("startBit", 2), _num("endBit", 21))
    props = _only(_convert(tmp_path, body), "pv-byte-led")["props"]
    assert (props["shift"], props["numBits"]) == (0, 16)


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({}, (0, 15)),
        ({"endBit": 2}, (0, 2)),
        ({"startBit": 4, "endBit": 7}, (4, 7)),
        # Each setter clamps on its own, in .ui order: startBit 20 against endBit 15 is under one row
        # (0..0), then endBit 22 from start 0 is over sixteen (0..15).
        ({"startBit": 20, "endBit": 22}, (0, 15)),
        # endBit 22 from start 0 is over sixteen (0..15), then startBit 20 against 15 is under one row.
        ({"endBit": 22, "startBit": 20}, (0, 0)),
        ({"startBit": 0, "endBit": 19}, (0, 15)),
        ({"startBit": 5, "endBit": 3}, (0, 0)),
    ],
)
def test_bit_range_follows_the_setters_in_ui_order(props, expected):
    assert bit_range(props) == expected


@pytest.mark.parametrize(
    ("props", "expected"),
    [({}, (0, 31)), ({"startBit": 8, "endBit": 2}, (0, 0)), ({"startBit": 4, "endBit": 40}, (0, 31))],
)
def test_bit_range_takes_cabytes_32_bit_word(props, expected):
    """caByte's setters are caBitnames' with endBit 31 and at most 32 bits (cabyte.cpp:169-196)."""
    assert bit_range(props, end=31, max_bits=32) == expected


# --------------------------------------------------------------------------
# caMimeDisplay
# --------------------------------------------------------------------------
def test_tests_ui_camimedisplay_two_entry_menu(tmp_path):
    """tests.ui camimedisplay (caQtDM_Tests/tests.ui:20077-20094)."""
    body = _widget(
        "caMimeDisplay",
        _str("label", "Help"),
        _str("labels", "Help1;Help2"),
        _str("files", "caQtDM.html;http://epics.web.psi.ch/software/caqtdm/qtDir/Help/MEDM.html"),
        name="camimedisplay",
        geom=_geom(910, 0, 171, 25),
    )
    node = _only(_convert(tmp_path, body), "regular-button")
    props = node["props"]
    assert props["label"] == "Help"
    assert props["actionsAsMenu"] is True
    assert props["actions"] == [
        {"type": "open_file", "file": "caQtDM.html", "description": "Help1"},
        {
            "type": "open_webpage",
            "url": "http://epics.web.psi.ch/software/caqtdm/qtDir/Help/MEDM.html",
            "description": "Help2",
        },
    ]
    warnings = node["warnings"]
    assert warnings.count(MIME_FILE_WARNING.format(widget="camimedisplay", file="caQtDM.html")) == 1
    assert sum("is opened by caQtDM's desktop handler" in w for w in warnings) == 1
    assert props["icon"] == MIME_ICON
    assert not any("mime.png" in w for w in warnings)


def test_tests_ui_camimedisplay_one_entry_runs_on_click(tmp_path):
    """tests.ui camimedisplay_2 (caQtDM_Tests/tests.ui:20096-20120)."""
    body = _widget(
        "caMimeDisplay",
        _str("label", "Help"),
        _color("background", 160, 160, 160),
        _str("labels", "Help"),
        _str("files", "http://epics.web.psi.ch/software/caqtdm/qtDir/Help/MEDM.html"),
        name="camimedisplay_2",
        geom=_geom(720, 0, 171, 25),
    )
    props = _only(_convert(tmp_path, body), "regular-button")["props"]
    assert props["actions"] == [
        {
            "type": "open_webpage",
            "url": "http://epics.web.psi.ch/software/caqtdm/qtDir/Help/MEDM.html",
            "description": "Help",
        }
    ]
    assert "actionsAsMenu" not in props
    assert props["backgroundColor"] == "#a0a0a0"


def test_tests_ui_camimedisplay_without_lists_has_entries_1_and_2(tmp_path):
    """tests.ui camimedisplay_3 (caQtDM_Tests/tests.ui:18911-18919): caRowColMenu's "1;2" lists."""
    body = _widget("caMimeDisplay", name="camimedisplay_3", geom=_geom(194, 400, 100, 22))
    node = _only(_convert(tmp_path, body), "regular-button")
    props = node["props"]
    assert props["actions"] == [
        {"type": "open_file", "file": "1", "description": "1"},
        {"type": "open_file", "file": "2", "description": "2"},
    ]
    assert props["actionsAsMenu"] is True
    assert "label" not in props
    assert (props["foregroundColor"], props["backgroundColor"]) == ("#000000", "#a0a0a4")
    assert sum("is opened by caQtDM's desktop handler" in w for w in node["warnings"]) == 2


def test_mime_entries_are_as_many_as_the_shortest_list(tmp_path):
    body = _widget("caMimeDisplay", _str("labels", "a;b;c"), _str("files", "x.pdf;y.pdf;z.pdf"), _str("args", "1;2"))
    props = _only(_convert(tmp_path, body), "regular-button")["props"]
    assert [a["file"] for a in props["actions"]] == ["x.pdf", "y.pdf"]


def test_mime_other_stacking_is_warned_and_drawn_as_menu(tmp_path):
    body = _widget(
        "caMimeDisplay", _str("label", "Docs"), _enum("stackingMode", "caRowColMenu::Stacking::Row"), name="m"
    )
    node = _only(_convert(tmp_path, body), "regular-button")
    assert node["props"]["actionsAsMenu"] is True
    assert MIME_STACKING_WARNING.format(widget="m", mode="Row") in node["warnings"]


def test_mime_dash_label_hides_the_icon(tmp_path):
    body = _widget("caMimeDisplay", _str("label", "-Docs"), name="m")
    node = _only(_convert(tmp_path, body), "regular-button")
    assert node["props"]["label"] == "Docs"
    assert "icon" not in node["props"]


def test_mime_refused_url_drops_its_entry(tmp_path):
    body = _widget("caMimeDisplay", _str("labels", "a;b"), _str("files", "javascript:alert(1);doc.pdf"), name="m")
    node = _only(_convert(tmp_path, body), "regular-button")
    assert node["props"]["actions"] == [{"type": "open_file", "file": "doc.pdf", "description": "b"}]
    assert any("javascript:alert(1)" in w for w in node["warnings"])
