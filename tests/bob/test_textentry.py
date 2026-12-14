"""Phoebus ``textentry``: its units, and when it writes an edit."""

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


def test_an_entry_writes_on_enter_and_states_no_revert_on_blur():
    """writeOnEnter states the whole behaviour (canopy-spec v0.4.0-als.1): Enter writes; leaving
    the field without Enter writes nothing and shows the channel's value again."""
    for extra in ("", "<multi_line>false</multi_line>", "<multi_line>true</multi_line>"):
        props = _entry(extra)["props"]
        assert props["writeOnEnter"] is True
        assert "revertOnBlur" not in props
