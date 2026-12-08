"""A widget with no ``<font>`` is drawn in Phoebus's default font: the conversion writes
its size on every type whose IR node carries a font size."""

from __future__ import annotations

import pytest

from pydmconverter.bob import bob_qt
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

#: Phoebus type -> the IR type it becomes, for every type with a font whose IR node
#: carries ``fontSize``.
CARRIES_FONT_SIZE = {
    "action_button": "regular-button",
    "bool_button": "pv-button",
    "choice": "pv-radio-group",
    "combo": "pv-enum-combobox",
    "label": "text-label",
    "multi_state_led": "pv-multi-state-led",
    "navtabs": "tabs",
    "radio": "pv-radio-group",
    "slide_button": "pv-toggle",
    "spinner": "pv-spinbox",
    "tabs": "tabs",
    "tank": "pv-tank",
    "text-symbol": "text-label",
    "textentry": "pv-text-input",
    "textupdate": "pv-label",
}


def _node(widget_type: str, font: str = "") -> dict:
    data = (
        f'<display version="2.0.0"><name>d</name><widget type="{widget_type}" version="2.0.0">'
        f"<name>W</name><pv_name>p</pv_name>{font}</widget></display>"
    ).encode()
    root = to_wire_dict(convert_bytes(data, kind="bob"))["root"]
    return root["children"][0]


@pytest.mark.parametrize(("widget_type", "ir_type"), sorted(CARRIES_FONT_SIZE.items()))
def test_a_widget_without_a_font_gets_the_phoebus_default_size(widget_type, ir_type):
    node = _node(widget_type)
    assert node["type"] == ir_type
    assert node["props"]["fontSize"] == bob_qt.default_font_size(widget_type) == 14


@pytest.mark.parametrize("widget_type", sorted(CARRIES_FONT_SIZE))
def test_an_authored_font_size_wins(widget_type):
    font = '<font><font name="Header 1" family="Liberation Sans" style="BOLD" size="22.0"/></font>'
    assert _node(widget_type, font)["props"]["fontSize"] == 22


def test_a_type_without_a_font_gets_no_size():
    assert "fontSize" not in _node("rectangle")["props"]
