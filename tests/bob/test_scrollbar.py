"""Phoebus ``scrollbar`` -> ``pv-scrollbar`` with its range, steps and orientation."""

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


def test_a_scrollbar_keeps_its_range_steps_and_orientation():
    node = _node(
        '<widget type="scrollbar"><name>B</name><pv_name>Dev:Pos</pv_name><minimum>-5</minimum>'
        "<maximum>5</maximum><limits_from_pv>false</limits_from_pv><increment>0.5</increment>"
        "<bar_length>2</bar_length><horizontal>false</horizontal><enabled>false</enabled></widget>"
    )
    assert node["type"] == "pv-scrollbar"
    props = node["props"]
    assert (props["pv"], props["minValue"], props["maxValue"], props["limitsFromPV"]) == ("Dev:Pos", -5, 5, False)
    assert (props["increment"], props["barLength"], props["orientation"]) == (0.5, 2, "vertical")
    assert (props["enabled"], props["alarmBorder"]) == (False, True)


def test_a_bare_scrollbar_is_horizontal():
    props = _node('<widget type="scrollbar"><name>B</name><pv_name>Dev:Pos</pv_name></widget>')["props"]
    assert props["orientation"] == "horizontal"


def test_a_password_guarded_scrollbar_is_shown_read_only():
    node = _node('<widget type="scrollbar"><name>B</name><pv_name>Dev:Pos</pv_name><password>x</password></widget>')
    assert node["type"] == "pv-label"
    assert any("shown read-only" in w for w in node["warnings"])
