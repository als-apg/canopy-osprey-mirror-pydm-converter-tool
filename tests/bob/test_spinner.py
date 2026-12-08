"""Phoebus ``spinner`` -> ``pv-spinbox`` with its format, precision, limits, increment and colours."""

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


def test_a_spinner_keeps_its_format_precision_limits_and_increment():
    node = _node(
        '<widget type="spinner"><name>S</name><pv_name>Dev:SP</pv_name><format>2</format>'
        "<precision>3</precision><minimum>-5</minimum><maximum>5</maximum><limits_from_pv>false</limits_from_pv>"
        "<increment>0.25</increment><buttons_on_left>true</buttons_on_left></widget>"
    )
    assert node["type"] == "pv-spinbox"
    props = node["props"]
    assert (props["format"], props["precision"], props["precisionFromPV"]) == ("exponential", 3, False)
    assert (props["minValue"], props["maxValue"], props["limitsFromPV"]) == (-5, 5, False)
    assert (props["increment"], props["buttonsOnLeft"]) == (0.25, True)


def test_a_bare_spinner_takes_the_phoebus_defaults():
    props = _node('<widget type="spinner"><name>S</name><pv_name>Dev:SP</pv_name><precision>-1</precision></widget>')[
        "props"
    ]
    assert "precision" not in props  # -1: the PV's
    assert (props["foregroundColor"], props["backgroundColor"], props["alarmBorder"]) == ("#000000", "#80ffff", True)
