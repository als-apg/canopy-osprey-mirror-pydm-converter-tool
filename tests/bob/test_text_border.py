"""Phoebus label and text update: their own border (border_width, border_color), drawn only when wider than 0."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>S</name>' + widgets + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def test_a_text_update_with_a_border_width_states_its_border_in_the_text_colour_by_default():
    (readout,) = _nodes(
        '<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name><border_width>1</border_width></widget>'
    )
    assert (readout["props"]["borderWidth"], readout["props"]["borderColor"]) == (1, "#000000")


def test_a_label_keeps_its_authored_border_colour():
    (label,) = _nodes(
        '<widget type="label"><name>L</name><text>BL</text><border_width>2</border_width>'
        '<border_color><color red="0" green="0" blue="255"/></border_color></widget>'
    )
    assert (label["props"]["borderWidth"], label["props"]["borderColor"]) == (2, "#0000ff")


def test_no_border_is_stated_for_a_width_of_0():
    label, readout = _nodes(
        '<widget type="label"><name>L</name><text>BL</text>'
        '<border_color><color red="0" green="0" blue="255"/></border_color></widget>'
        '<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name><border_width>0</border_width></widget>'
    )
    assert "borderWidth" not in label["props"] and "borderColor" not in label["props"]
    assert "borderWidth" not in readout["props"]
