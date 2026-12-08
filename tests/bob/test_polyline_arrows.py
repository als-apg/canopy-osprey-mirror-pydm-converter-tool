"""Phoebus polyline: the length of its arrows (arrow_length, 20 by default), stated only with an arrow."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_POINTS = '<points><point x="0" y="0"/><point x="40" y="0"/></points>'


def _line(extra: str) -> dict:
    widget = f'<widget type="polyline"><name>P</name><width>40</width><height>1</height>{_POINTS}{extra}</widget>'
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (line,) = wire["root"]["children"]
    return line


def test_an_arrow_takes_the_default_length_of_20():
    props = _line("<arrows>2</arrows>")["props"]
    assert (props["arrowEnd"], props["arrowStart"], props["arrowLength"]) == (True, False, 20)


def test_an_arrow_keeps_its_authored_length():
    line = _line("<arrows>3</arrows><arrow_length>15</arrow_length>")
    assert line["props"]["arrowLength"] == 15
    assert not any("arrow_length" in w for w in line.get("warnings", []))


def test_a_line_without_arrows_states_no_length():
    assert "arrowLength" not in _line("<arrow_length>15</arrow_length>")["props"]
