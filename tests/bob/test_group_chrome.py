"""A Phoebus group's chrome: title colour and font, frame line, fill.

``GroupWidget`` defaults: ``foreground_color`` and ``line_color`` the named colour Text,
``background_color`` Background, ``transparent`` false, ``font`` the Default font (14).
``GroupRepresentation`` draws the title in ``foreground_color`` with ``font``, the frame in
``line_color`` (style 0 GROUP_BOX, 1 TITLE as a bar filled with it, 2 LINE; 3 NONE draws
none) and fills the box with ``background_color`` unless transparent. A version 2 file
has no ``line_color``: the frame took ``foreground_color``, and a TITLE bar's text took
``background_color`` (``GroupWidget.configureFromXML``).
"""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_RGB_187 = '<color red="187" green="187" blue="187"></color>'
_RGB_RED = '<color red="255" green="0" blue="0"></color>'
_RGB_BLUE = '<color red="0" green="0" blue="255"></color>'


def _group(body: str = "", *, version: str = "3.0.0") -> dict:
    xml = (
        '<display version="2.0.0"><name>d</name>'
        f'<widget type="group" version="{version}"><name>Beam</name><x>10</x><y>10</y>'
        f"<width>200</width><height>100</height>{body}</widget></display>"
    )
    wire = to_wire_dict(convert_bytes(xml.encode(), kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"][0]


def test_default_group_box_carries_phoebus_title_line_and_fill():
    node = _group()
    assert node["type"] == "group-box"
    props = node["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["lineColor"] == "#000000"
    assert props["backgroundColor"] == "#ffffff"
    assert props["fontSize"] == 14
    assert "titleStyle" not in props


def test_authored_colours_and_font_are_carried():
    node = _group(
        f"<foreground_color>{_RGB_RED}</foreground_color>"
        f"<line_color>{_RGB_BLUE}</line_color>"
        f"<background_color>{_RGB_187}</background_color>"
        '<font><font family="Liberation Sans" style="BOLD" size="18.0"></font></font>'
    )
    props = node["props"]
    assert props["foregroundColor"] == "#ff0000"
    assert props["lineColor"] == "#0000ff"
    assert props["backgroundColor"] == "#bbbbbb"
    assert props["fontSize"] == 18
    assert props["fontWeight"] == "bold"


def test_transparent_group_has_no_fill():
    props = _group("<transparent>true</transparent>")["props"]
    assert "backgroundColor" not in props
    assert props["foregroundColor"] == "#000000"


def test_title_style_is_a_bar():
    assert _group("<style>1</style>")["props"]["titleStyle"] == "bar"


def test_line_style_is_a_frame_without_title():
    node = _group(f"<style>2</style><line_color>{_RGB_BLUE}</line_color>")
    assert node["type"] == "group"
    assert node["props"]["lineColor"] == "#0000ff"
    assert node["props"]["backgroundColor"] == "#ffffff"
    assert "foregroundColor" not in node["props"]
    assert "droppedProps" not in node


def test_none_style_draws_no_frame():
    node = _group("<style>3</style>")
    assert node["type"] == "group"
    assert "lineColor" not in node["props"]
    assert node["props"]["backgroundColor"] == "#ffffff"
    assert "droppedProps" not in node


def test_version_2_frame_takes_the_foreground():
    props = _group(f"<foreground_color>{_RGB_RED}</foreground_color>", version="2.0.0")["props"]
    assert props["foregroundColor"] == "#ff0000"
    assert props["lineColor"] == "#ff0000"


def test_version_2_title_bar_text_takes_the_background():
    props = _group(
        f"<style>1</style><foreground_color>{_RGB_RED}</foreground_color>"
        f"<background_color>{_RGB_BLUE}</background_color>",
        version="2.0.0",
    )["props"]
    assert props["lineColor"] == "#ff0000"
    assert props["foregroundColor"] == "#0000ff"
    assert props["backgroundColor"] == "#0000ff"
