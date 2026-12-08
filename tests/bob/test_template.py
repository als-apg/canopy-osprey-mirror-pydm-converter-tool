"""Phoebus ``template`` -> a group of ``embedded-display`` nodes, one per instance."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str, display_macros: str = "") -> dict:
    data = f'<display version="2.0.0"><name>S</name>{display_macros}{widget}</display>'.encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def _instances(*macros: dict[str, str]) -> str:
    body = "".join(
        "<instance><macros>" + "".join(f"<{k}>{v}</{k}>" for k, v in m.items()) + "</macros></instance>" for m in macros
    )
    return f"<instances>{body}</instances>"


def test_a_column_of_instances_each_with_its_macros():
    node = _node(
        '<widget type="template"><name>T</name><file>row.bob</file><x>10</x><y>20</y>'
        "<width>200</width><height>110</height><macros><P>DEV</P></macros>"
        + _instances({"N": "1"}, {"N": "2"}, {"N": "$(P):3"})
        + "</widget>"
    )
    assert node["type"] == "group"
    kids = node["children"]
    assert [k["type"] for k in kids] == ["embedded-display"] * 3
    # 110 = 3 copies 10 apart: 30 each.
    assert [k["geometry"] for k in kids] == [
        {"x": 10, "y": 20, "width": 200, "height": 30},
        {"x": 10, "y": 60, "width": 200, "height": 30},
        {"x": 10, "y": 100, "width": 200, "height": 30},
    ]
    assert kids[0]["props"]["file"] == "row.screen.json"
    assert [k["props"]["macros"] for k in kids] == [
        {"P": "DEV", "N": "1"},
        {"P": "DEV", "N": "2"},
        {"P": "DEV", "N": "DEV:3"},
    ]


def test_a_wrapped_row_with_its_gap():
    node = _node(
        '<widget type="template"><name>T</name><file>cell.bob</file><horizontal>true</horizontal>'
        "<gap>5</gap><wrap_count>2</wrap_count><width>105</width><height>45</height>"
        + _instances({"N": "1"}, {"N": "2"}, {"N": "3"})
        + "</widget>"
    )
    assert [(k["geometry"]["x"], k["geometry"]["y"]) for k in node["children"]] == [(0, 0), (55, 0), (0, 25)]
    assert {(k["geometry"]["width"], k["geometry"]["height"]) for k in node["children"]} == {(50, 20)}


def test_a_template_file_led_by_a_macro_is_kept():
    node = _node(
        '<widget type="template"><name>T</name><file>$(DIR)row.bob</file>' + _instances({"N": "1"}) + "</widget>"
    )
    assert [k["props"]["file"] for k in node["children"]] == ["${DIR}row.screen.json"]


def test_a_template_file_default_names_the_converted_screen():
    node = _node(
        '<widget type="template"><name>T</name><file>$(F=row.bob)</file>' + _instances({"N": "1"}) + "</widget>"
    )
    assert [k["props"]["file"] for k in node["children"]] == ["${F=row.screen.json}"]


def test_a_template_file_default_that_names_a_host_is_refused():
    node = _node(
        '<widget type="template"><name>T</name><file>$(F=https://evil.example/t.bob)</file>'
        + _instances({"N": "1"})
        + "</widget>"
    )
    assert not node.get("children")


def test_a_template_without_a_file_path_shows_nothing_and_says_so():
    node = _node('<widget type="template"><name>T</name><file>https://evil.example/row.bob</file></widget>')
    assert node["type"] == "group" and "children" not in node
    assert any("not a file path" in w for w in node["warnings"])
