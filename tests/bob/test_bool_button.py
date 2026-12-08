"""Phoebus ``bool_button`` -> ``pv-button`` with its LED, labels and face colours."""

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


def test_a_bare_state_button_shows_its_led_on_a_button_face():
    node = _node(
        '<widget type="bool_button" version="2.0.0"><name>OnCtrl</name><width>70</width><height>20</height>'
        '<pv_name>DEV:PV1</pv_name><off_color><color red="255" green="0" blue="0"/></off_color></widget>'
    )
    assert node["type"] == "pv-button"
    props = node["props"]
    assert (props["showLed"], props["onLabel"], props["offLabel"]) == (True, "On", "Off")
    assert (props["onColor"], props["offColor"]) == ("#3cff3c", "#ff0000")
    # Button_Background and Text from the built-in colour table.
    assert (props["backgroundColor"], props["foregroundColor"]) == ("#d2d2d2", "#000000")
    assert "labelsFromPV" not in props


def test_a_state_button_without_led_and_with_labels_from_the_channel_says_so():
    props = _node(
        '<widget type="bool_button"><name>B</name><pv_name>DEV:PV1</pv_name><show_led>false</show_led>'
        "<labels_from_pv>true</labels_from_pv><on_label>Open</on_label></widget>"
    )["props"]
    assert (props["showLed"], props["labelsFromPV"], props["onLabel"]) == (False, True, "Open")
