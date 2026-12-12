"""Phoebus ``byte_monitor`` -> ``pv-byte-led`` with what decides its bits' look.

``ByteMonitorWidget``: 8 bits from bit 0, horizontal, round LEDs, the start bit last
(right or bottom) unless ``bitReverse``; off 60,100,60, on 60,255,60; its ``labels``
in the foreground colour (default the named colour Text) and the widget font.
"""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_RED = '<color red="255" green="0" blue="0"></color>'
_BOLD_10 = '<font><font family="Liberation Sans" style="BOLD" size="10.0"></font></font>'


def _xml(body: str) -> bytes:
    return (
        '<display version="2.0.0"><name>d</name>'
        '<widget type="byte_monitor" version="2.0.0"><name>B</name><x>0</x><y>0</y>'
        f"<width>59</width><height>226</height><pv_name>Dev:Bits</pv_name>{body}</widget></display>"
    ).encode()


def _node(body: str = "") -> dict:
    wire = to_wire_dict(convert_bytes(_xml(body), kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    assert node["type"] == "pv-byte-led"
    return node


def test_defaults_put_the_start_bit_last_in_phoebus_colours():
    props = _node()["props"]
    assert props["bigEndian"] is True
    assert props["onColor"] == "#3cff3c"
    assert props["offColor"] == "#3c643c"
    assert props["foregroundColor"] == "#000000"
    assert props["fontSize"] == 14
    assert "labels" not in props
    assert "square" not in props


def test_labels_square_reverse_and_text_style_are_carried():
    node = _node(
        "<numBits>3</numBits><startBit>2</startBit><bitReverse>true</bitReverse>"
        "<horizontal>false</horizontal><square>true</square>"
        "<labels><text>One</text><text>Two</text><text>$(P)Three</text></labels>"
        f"<foreground_color>{_RED}</foreground_color>{_BOLD_10}"
    )
    props = node["props"]
    assert props["labels"] == ["One", "Two", "${P}Three"]
    assert (props["numBits"], props["shift"], props["orientation"]) == (3, 2, "vertical")
    assert props["square"] is True
    assert "bigEndian" not in props
    assert props["foregroundColor"] == "#ff0000"
    assert (props["fontSize"], props["fontWeight"]) == (10, "bold")


def test_an_empty_label_list_writes_none():
    assert "labels" not in _node("<labels></labels>")["props"]


def test_labels_bit_order_and_shape_are_consumed_not_dropped():
    body = "<bitReverse>true</bitReverse><square>true</square><labels><text>A</text></labels>"
    (node,) = convert_bytes(_xml(body), kind="bob").root.children
    assert not {"labels", "bitReverse", "square"} & set(node.dropped_props)
