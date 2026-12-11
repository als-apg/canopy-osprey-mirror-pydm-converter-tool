"""Phoebus ``scaledslider`` -> ``pv-slider``: its scale of round values is drawn unless the file turns it off."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def test_a_scaled_slider_draws_its_scale_unless_the_file_turns_it_off():
    shown = _node('<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name></widget>')
    assert shown["type"] == "pv-slider"
    assert shown["props"]["showScale"] is True
    hidden = _node(
        '<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name><show_scale>false</show_scale></widget>'
    )
    assert hidden["props"]["showScale"] is False


def test_a_scaled_slider_carries_its_font_size_for_its_scale():
    sized = _node(
        '<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name>'
        '<font><font family="Liberation Sans" style="REGULAR" size="8.0"></font></font></widget>'
    )
    assert sized["props"]["fontSize"] == 8
    # No font: Phoebus's default font size, as on every type with a font.
    plain = _node('<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name></widget>')
    assert plain["props"]["fontSize"] == 14


def test_a_scaled_slider_is_transparent_unless_the_file_says_otherwise():
    colour = '<background_color><color red="187" green="187" blue="187"/></background_color>'
    # ScaledSliderWidget is transparent by default: its background colour is not painted.
    default = _node('<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name>' + colour + "</widget>")
    assert default["props"]["transparent"] is True
    opaque = _node(
        '<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name>'
        "<transparent>false</transparent>" + colour + "</widget>"
    )
    assert "transparent" not in opaque["props"]
    assert opaque["props"]["backgroundColor"] == "#bbbbbb"
    # Not transparent and no colour: it is filled in the Background colour.
    plain = _node(
        '<widget type="scaledslider"><name>S</name><pv_name>DEV:SP</pv_name><transparent>false</transparent></widget>'
    )
    assert plain["props"]["backgroundColor"] == "#ffffff"
