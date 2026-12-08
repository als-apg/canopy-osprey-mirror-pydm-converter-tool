"""Phoebus ``byte_monitor`` -> ``pv-byte-led`` with its bit order, shape, orientation and labels."""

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


def test_a_bare_byte_monitor_takes_the_phoebus_defaults():
    node = _node('<widget type="byte_monitor"><name>M</name><pv_name>DEV:PV1</pv_name></widget>')
    assert node["type"] == "pv-byte-led"
    props = node["props"]
    # The highest bit first, round LEDs in a row, green on dark green.
    assert (props["bigEndian"], props["square"], props["orientation"]) == (True, False, "horizontal")
    assert (props["onColor"], props["offColor"], props["foregroundColor"]) == ("#3cff3c", "#3c643c", "#000000")
    assert "labels" not in props


def test_a_reversed_square_column_keeps_its_labels_and_font():
    props = _node(
        '<widget type="byte_monitor"><name>M</name><pv_name>DEV:PV1</pv_name><startBit>4</startBit>'
        "<numBits>3</numBits><bitReverse>true</bitReverse><horizontal>false</horizontal><square>true</square>"
        '<labels><text>Ready</text><text>$(NAME)</text><text></text></labels><font><font size="10"/></font></widget>'
    )["props"]
    assert (props["bigEndian"], props["square"], props["orientation"]) == (False, True, "vertical")
    assert (props["shift"], props["numBits"], props["fontSize"]) == (4, 3, 10)
    assert props["labels"] == ["Ready", "${NAME}", ""]
