"""Phoebus ``tank`` and ``thermometer`` -> ``pv-tank`` and ``pv-thermometer``."""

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


def test_a_tank_keeps_its_range_colours_scale_and_orientation():
    node = _node(
        '<widget type="tank"><name>T</name><pv_name>Dev:Level</pv_name><minimum>0</minimum><maximum>5</maximum>'
        "<limits_from_pv>false</limits_from_pv>"
        '<fill_color><color red="0" green="128" blue="0"/></fill_color><scale_visible>false</scale_visible>'
        "<opposite_scale_visible>true</opposite_scale_visible><log_scale>true</log_scale>"
        "<horizontal>true</horizontal></widget>"
    )
    assert node["type"] == "pv-tank"
    props = node["props"]
    assert (props["pv"], props["minValue"], props["maxValue"], props["limitsFromPV"]) == ("Dev:Level", 0, 5, False)
    assert (props["fillColor"], props["scaleVisible"], props["oppositeScaleVisible"]) == ("#008000", False, True)
    assert (props["logScale"], props["orientation"]) == (True, "horizontal")


def test_a_bare_tank_takes_the_phoebus_defaults():
    props = _node('<widget type="tank"><name>T</name><pv_name>Dev:Level</pv_name></widget>')["props"]
    assert (props["fillColor"], props["emptyColor"], props["orientation"]) == ("#0000ff", "#c0c0c0", "vertical")
    assert (props["foregroundColor"], props["backgroundColor"], props["alarmBorder"]) == ("#000000", "#f0f0f0", True)


def test_a_thermometer_keeps_its_range_and_fill():
    node = _node(
        '<widget type="thermometer"><name>T</name><pv_name>Dev:Temp</pv_name><minimum>10</minimum>'
        "<maximum>40</maximum><limits_from_pv>false</limits_from_pv></widget>"
    )
    assert node["type"] == "pv-thermometer"
    props = node["props"]
    assert (props["pv"], props["minValue"], props["maxValue"], props["limitsFromPV"]) == ("Dev:Temp", 10, 40, False)
    assert (props["fillColor"], props["alarmBorder"]) == ("#3cff3c", True)
