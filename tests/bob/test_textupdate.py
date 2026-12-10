"""Phoebus ``textupdate``: its units."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _readback(extra: str = "") -> dict:
    data = (
        '<display version="2.0.0"><name>D</name><widget type="textupdate" version="2.0.0"><name>R</name>'
        f"<pv_name>DEV:PV1</pv_name>{extra}</widget></display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    assert node["type"] == "pv-label"
    return node


def test_units_show_unless_show_units_is_false():
    # TextUpdateWidget creates show_units true, so a .bob leaves it out unless it is false.
    assert _readback()["props"]["showUnits"] is True
    assert _readback("<show_units>false</show_units>")["props"]["showUnits"] is False
