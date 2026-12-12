"""A converted widget's text and lines carry Phoebus's colours, never none.

A converted screen brings its own background, so a widget that draws text or lines
must carry the colour Phoebus draws them in: the authored one, else the widget's
default (``CheckBoxWidget``, ``MeterWidget``, ``XYPlotWidget``: foreground the named
colour Text, background Background; the meter's needle 255,5,7 and knob 177,166,155;
an XY plot's Y axis its own ``color``, default Text; its X axis the foreground).
"""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_RED = '<color red="255" green="0" blue="0"></color>'
_GREY = '<color red="187" green="187" blue="187"></color>'
_BOLD_18 = '<font><font family="Liberation Sans" style="BOLD" size="18.0"></font></font>'


def _node(wtype: str, body: str = "") -> dict:
    xml = (
        '<display version="2.0.0"><name>d</name>'
        f'<widget type="{wtype}" version="2.0.0"><name>W</name><x>0</x><y>0</y>'
        f"<width>200</width><height>100</height>{body}</widget></display>"
    )
    wire = to_wire_dict(convert_bytes(xml.encode(), kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"][0]


def test_checkbox_label_defaults_to_text_and_the_default_font():
    props = _node("checkbox", "<pv_name>X</pv_name><label>On</label>")["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["fontSize"] == 14


def test_checkbox_label_carries_the_authored_colour_and_font():
    props = _node("checkbox", f"<pv_name>X</pv_name><foreground_color>{_RED}</foreground_color>{_BOLD_18}")["props"]
    assert props["foregroundColor"] == "#ff0000"
    assert props["fontSize"] == 18
    assert props["fontWeight"] == "bold"


def test_meter_defaults():
    props = _node("meter", "<pv_name>X</pv_name>")["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["backgroundColor"] == "#ffffff"
    assert props["needleColor"] == "#ff0507"
    assert props["knobColor"] == "#b1a69b"
    assert props["fontSize"] == 14


def test_meter_authored_colours():
    props = _node(
        "meter",
        f"<pv_name>X</pv_name><foreground_color>{_RED}</foreground_color>"
        f"<background_color>{_GREY}</background_color><needle_color>{_RED}</needle_color>",
    )["props"]
    assert props["foregroundColor"] == "#ff0000"
    assert props["backgroundColor"] == "#bbbbbb"
    assert props["needleColor"] == "#ff0000"


def test_xyplot_defaults():
    props = _node("xyplot")["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["backgroundColor"] == "#ffffff"


def test_xyplot_authored_foreground_background_and_y_axis_colour():
    props = _node(
        "xyplot",
        f"<foreground_color>{_RED}</foreground_color><background_color>{_GREY}</background_color>"
        f"<y_axes><y_axis><title>A</title><color>{_RED}</color></y_axis><y_axis><title>B</title></y_axis></y_axes>",
    )["props"]
    assert props["foregroundColor"] == "#ff0000"
    assert props["backgroundColor"] == "#bbbbbb"
    first, second = props["yAxes"]
    assert first["color"] == "#ff0000"
    assert second["color"] == "#000000"  # Text, not the foreground
    assert "color" not in props["xAxis"]  # the X axis is drawn in the foreground
