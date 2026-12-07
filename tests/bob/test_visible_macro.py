"""A ``.bob`` ``visible`` written with a macro is carried for the runtime to substitute."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _label(visible: str) -> dict:
    data = (
        '<display version="2.0.0"><name>D</name><widget type="label" version="2.0.0"><name>L</name>'
        f"<text>T</text><visible>{visible}</visible></widget></display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def test_a_visible_written_with_a_macro_is_carried_as_its_text():
    node = _label("$(SHOW=false)")
    assert node["props"]["visible"] == "${SHOW=false}"
    assert not any("coerce" in w for w in node.get("warnings", []))


def test_a_literal_visible_is_as_before():
    assert _label("false")["props"]["visible"] is False
    assert "visible" not in _label("true")["props"]
