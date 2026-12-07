"""A Phoebus text update on a formula PV of one number shows that number as text."""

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


def test_a_constant_formula_is_the_text_at_the_widget_precision():
    node = _node('<widget type="textupdate"><name>V</name><pv_name>=1.5</pv_name><precision>3</precision></widget>')
    assert node["type"] == "pv-label"
    assert node["props"]["text"] == "1.500"
    assert "pv" not in node["props"]


def test_without_a_precision_it_is_the_number_as_written():
    node = _node('<widget type="textupdate"><name>V</name><pv_name>= 2.25 </pv_name></widget>')
    assert node["props"]["text"] == "2.25"
    assert not any("not lowered" in w for w in node.get("warnings", []))
