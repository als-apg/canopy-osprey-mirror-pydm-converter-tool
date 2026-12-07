"""Phoebus ``textentry``: its units, and what a field that loses the focus does with an edit."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _entry(extra: str = "") -> dict:
    data = (
        '<display version="2.0.0"><name>D</name><widget type="textentry" version="3.0.0"><name>E</name>'
        f"<pv_name>DEV:PV1</pv_name>{extra}</widget></display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    assert node["type"] == "pv-text-input"
    return node


def test_units_show_unless_show_units_is_false():
    assert _entry()["props"]["showUnits"] is True
    assert _entry("<show_units>false</show_units>")["props"]["showUnits"] is False


def test_a_single_line_entry_reverts_an_edit_when_it_loses_the_focus():
    assert _entry()["props"]["revertOnBlur"] is True
    assert _entry("<multi_line>false</multi_line>")["props"]["revertOnBlur"] is True


def test_a_multi_line_entry_keeps_sending_its_edit_when_it_loses_the_focus():
    assert "revertOnBlur" not in _entry("<multi_line>true</multi_line>")["props"]
