"""Phoebus ``choice`` and ``radio`` -> ``pv-radio-group`` drawn as Phoebus draws each."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>C</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


@pytest.mark.parametrize("wtype, variant", [("choice", "buttons"), ("radio", "radio")])
def test_each_type_names_how_it_is_drawn(wtype, variant):
    node = _node(f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name></widget>')
    assert node["type"] == "pv-radio-group"
    assert node["props"]["variant"] == variant


@pytest.mark.parametrize("wtype", ["choice", "radio"])
def test_orientation_is_always_written_and_horizontal_by_default(wtype):
    default = _node(f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name></widget>')
    column = _node(
        f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name><horizontal>false</horizontal></widget>'
    )
    assert default["props"]["orientation"] == "horizontal"
    assert column["props"]["orientation"] == "vertical"


@pytest.mark.parametrize("wtype", ["choice", "radio"])
def test_written_items_are_carried_and_items_come_from_the_channel_unless_set_off(wtype):
    node = _node(
        f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name>'
        "<items><item>Off</item><item>On</item><item>$(MODE)</item></items></widget>"
    )
    assert node["props"]["items"] == ["Off", "On", "${MODE}"]
    assert node["props"]["itemsFromPV"] is True
    own = _node(
        f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name><items_from_pv>false</items_from_pv></widget>'
    )
    assert own["props"]["itemsFromPV"] is False


@pytest.mark.parametrize("wtype", ["choice", "radio"])
def test_without_written_items_the_phoebus_default_pair_is_carried(wtype):
    node = _node(f'<widget type="{wtype}"><name>W</name><pv_name>DEV:PV1</pv_name></widget>')
    assert node["props"]["items"] == ["Item 1", "Item 2"]


def test_a_choice_carries_its_selected_colour_grey_200_by_default():
    default = _node('<widget type="choice"><name>W</name><pv_name>DEV:PV1</pv_name></widget>')
    red = _node(
        '<widget type="choice"><name>W</name><pv_name>DEV:PV1</pv_name>'
        '<selected_color><color red="255" green="0" blue="0"/></selected_color></widget>'
    )
    assert default["props"]["selectedColor"] == "#c8c8c8"
    assert red["props"]["selectedColor"] == "#ff0000"


def test_a_radio_keeps_its_font_size():
    node = _node(
        '<widget type="radio"><name>W</name><pv_name>DEV:PV1</pv_name><width>55</width><height>16</height>'
        '<font><font family="Sans" style="BOLD" size="12.0"/></font><horizontal>false</horizontal></widget>'
    )
    assert node["props"]["fontSize"] == 12
    assert (node["geometry"]["width"], node["geometry"]["height"]) == (55, 16)
