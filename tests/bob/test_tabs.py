"""Phoebus ``tabs`` -> a tab container naming its pages, one group per page."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_TABS = b"""<?xml version="1.0" encoding="UTF-8"?>
<display version="2.0.0">
  <name>Pages</name>
  <widget type="tabs" version="2.0.0">
    <name>Book</name>
    <x>10</x>
    <y>20</y>
    <width>400</width>
    <height>300</height>
    <macros><DEV>Dev1</DEV></macros>
    <active_tab>1</active_tab>
    <tabs>
      <tab>
        <name>Status</name>
        <children>
          <widget type="label" version="2.0.0">
            <name>Caption</name>
            <x>5</x>
            <y>6</y>
            <text>$(DEV) status</text>
          </widget>
          <widget type="group" version="2.0.0">
            <name>Inner</name>
            <x>40</x>
            <y>50</y>
            <style>3</style>
            <widget type="textupdate" version="2.0.0">
              <name>Value</name>
              <x>2</x>
              <y>3</y>
              <pv_name>$(DEV):Value</pv_name>
            </widget>
          </widget>
        </children>
      </tab>
      <tab>
        <name>Control</name>
        <children>
          <widget type="action_button" version="3.0.0">
            <name>Start</name>
            <x>7</x>
            <y>8</y>
            <actions>
              <action type="write_pv">
                <pv_name>$(DEV):Start</pv_name>
                <value>1</value>
                <description>Start</description>
              </action>
            </actions>
            <rules>
              <rule name="hide" prop_id="visible" out_exp="false">
                <exp bool_exp="pv0 == 0"><value>false</value></exp>
                <pv_name>$(DEV):Ready</pv_name>
              </rule>
            </rules>
          </widget>
        </children>
      </tab>
    </tabs>
  </widget>
</display>
"""


def _wire(data: bytes) -> dict:
    return to_wire_dict(convert_bytes(data, kind="bob"))


def _tabs_node(wire: dict) -> dict:
    (node,) = [child for child in wire["root"]["children"] if child["type"] == "tabs"]
    return node


def _pages(node: dict) -> list[dict]:
    return [child for child in node["children"] if child["type"] == "group"]


def test_tabs_output_validates():
    assert validate_screen_json(_wire(_TABS)) == []


def test_every_page_keeps_its_widgets_relative_to_the_page_body():
    pages = _pages(_tabs_node(_wire(_TABS)))
    assert len(pages) == 2
    body = {"x": 10, "y": 50, "width": 400, "height": 270}
    assert [page["geometry"] for page in pages] == [body, body]
    caption, inner = pages[0]["children"]
    assert caption["props"]["text"] == "Dev1 status"
    assert (caption["geometry"]["x"], caption["geometry"]["y"]) == (15, 56)
    (value,) = inner["children"]
    assert value["props"]["pv"] == "Dev1:Value"
    assert (value["geometry"]["x"], value["geometry"]["y"]) == (52, 103)


def test_actions_and_rules_inside_a_page_convert():
    (start,) = _pages(_tabs_node(_wire(_TABS)))[1]["children"]
    assert start["type"] == "regular-button"
    assert start["props"]["actions"] == [
        {"type": "write_pv", "pvName": "Dev1:Start", "value": "1", "description": "Start"}
    ]
    (rule,) = start["rules"]
    assert rule["targetProperty"] == "visible"
    assert rule["pvs"] == [{"name": "Dev1:Ready", "trigger": True}]


def test_the_container_names_its_pages_and_the_page_shown_first():
    node = _tabs_node(_wire(_TABS))
    assert node["props"] == {
        "tabs": ["Status", "Control"],
        "activeTab": 1,
        "tabHeight": 30,
        "tabDirection": "horizontal",
        "backgroundColor": "#ffffff",
        "fontSize": 14,
    }
    assert [child["type"] for child in node["children"]] == ["group", "group"]
    assert not any(child.get("rules") for child in node["children"])


def test_vertical_tabs_put_the_page_body_beside_the_header_band():
    data = _TABS.replace(b"<active_tab>1</active_tab>", b"<direction>1</direction><tab_height>40</tab_height>")
    node = _tabs_node(_wire(data))
    assert _pages(node)[0]["geometry"] == {"x": 50, "y": 20, "width": 360, "height": 300}
    assert (node["props"]["tabDirection"], node["props"]["tabHeight"], node["props"]["activeTab"]) == (
        "vertical",
        40,
        0,
    )


def test_no_local_channel_is_made():
    assert "loc://" not in str(_wire(_TABS))


def test_a_local_initializer_on_a_hidden_page_gets_a_declarer():
    data = _TABS.replace(b"<pv_name>$(DEV):Value</pv_name>", b"<pv_name>loc://mode&lt;VLong&gt;(3)</pv_name>")
    root = _wire(data)["root"]["children"]
    # Page 0 is not shown at load (active_tab 1), so its widget cannot declare the PV.
    assert root[0]["type"] == "pv-label"
    assert root[0]["props"]["pv"] == "loc://mode?type=int&init=3"
