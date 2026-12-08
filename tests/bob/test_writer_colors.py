"""Foreground and background colours of buttons, entries, combos, choices, radios and sliders."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_RED = '<color red="255" green="0" blue="0"/>'
_GREY = '<color red="200" green="200" blue="200"/>'


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>C</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


@pytest.mark.parametrize(
    "wtype, ir_type",
    [
        ("action_button", "regular-button"),
        ("textentry", "pv-text-input"),
        ("combo", "pv-enum-combobox"),
        ("choice", "pv-radio-group"),
        ("radio", "pv-radio-group"),
        ("scaledslider", "pv-slider"),
    ],
)
def test_authored_colours_are_kept(wtype, ir_type):
    node = _node(
        f'<widget type="{wtype}"><name>W</name><pv_name>Dev:V</pv_name>'
        f"<foreground_color>{_RED}</foreground_color><background_color>{_GREY}</background_color></widget>"
    )
    assert node["type"] == ir_type
    assert (node["props"]["foregroundColor"], node["props"]["backgroundColor"]) == ("#ff0000", "#c8c8c8")


@pytest.mark.parametrize(
    "wtype, colors",
    [
        ("action_button", ("#000000", "#d2d2d2")),  # Text, Button_Background
        ("textentry", ("#000000", "#80ffff")),  # Text, Write_Background
        ("combo", ("#000000", "#d2d2d2")),
        ("choice", ("#000000", "#d2d2d2")),
        ("radio", ("#000000", None)),
        ("scaledslider", ("#000000", None)),
    ],
)
def test_the_phoebus_named_defaults_fill_in(wtype, colors):
    node = _node(f'<widget type="{wtype}"><name>W</name><pv_name>Dev:V</pv_name></widget>')
    assert (node["props"].get("foregroundColor"), node["props"].get("backgroundColor")) == colors
