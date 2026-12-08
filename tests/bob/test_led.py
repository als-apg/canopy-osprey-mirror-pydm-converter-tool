"""Phoebus ``led`` -> ``pv-led`` drawn as Phoebus draws it: its shape, line, labels and font."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>S</name>' + widgets + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def test_a_square_led_keeps_its_shape_line_label_and_font():
    (led,) = _nodes(
        '<widget type="led" version="2.0.0"><name>Fault</name><width>20</width><height>20</height>'
        "<pv_name>DEV:PV1</pv_name><square>true</square>"
        '<line_color><color red="255" green="255" blue="255" alpha="0"/></line_color>'
        '<on_color><color red="255" green="0" blue="0"/></on_color><on_label>X</on_label>'
        '<foreground_color><color red="0" green="0" blue="255"/></foreground_color>'
        '<font><font family="Liberation Sans" size="14" style="BOLD"/></font></widget>'
    )
    assert led["type"] == "pv-led"
    props = led["props"]
    assert (props["square"], props["lineColor"], props["onLabel"]) == (True, "#ffffff00", "X")
    assert (props["foregroundColor"], props["fontSize"], props["onColor"]) == ("#0000ff", 14, "#ff0000")
    assert "offLabel" not in props


def test_a_bare_led_is_round_with_text_in_the_text_colour_and_default_font():
    (led,) = _nodes('<widget type="led"><name>L</name><pv_name>DEV:PV1</pv_name></widget>')
    props = led["props"]
    assert (props["square"], props["foregroundColor"], props["fontSize"]) == (False, "#000000", 14)
    assert not {"onLabel", "offLabel", "lineColor", "labelsFromPV"} & set(props)


def test_an_led_with_labels_from_the_channel_says_so():
    (led,) = _nodes(
        '<widget type="led"><name>L</name><pv_name>DEV:PV1</pv_name><labels_from_pv>true</labels_from_pv>'
        "<off_label>Closed</off_label></widget>"
    )
    assert (led["props"]["labelsFromPV"], led["props"]["offLabel"]) == (True, "Closed")
