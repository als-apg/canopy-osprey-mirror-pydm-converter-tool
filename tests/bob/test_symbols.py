"""Phoebus ``symbol`` / ``text-symbol`` -> an image / a label whose content a rule picks."""

from __future__ import annotations

from pydmconverter.bob.rules import syntax_check
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def _symbols(*items: str) -> str:
    return "<symbols>" + "".join(f"<symbol>{s}</symbol>" for s in items) + "</symbols>"


def test_a_symbol_shows_the_image_its_value_picks():
    node = _node(
        '<widget type="symbol"><name>S</name><pv_name>Dev:State</pv_name>'
        + _symbols("img/off.png", "img/on.png", "img/fault.svg")
        + "<initial_index>1</initial_index></widget>"
    )
    assert node["type"] == "image-view"
    assert node["props"] == {"src": "img/on.png"}
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "src"
    assert rule["pvs"] == [{"name": "Dev:State", "trigger": True}]
    assert [(c["expression"], c["value"]) for c in rule["conditions"]] == [
        ("{0} > -1 and {0} < 1", "img/off.png"),
        ("{0} >= 1 and {0} < 2", "img/on.png"),
        ("{0} >= 2 and {0} < 3", "img/fault.svg"),
    ]
    assert rule["default"] == ""  # an index outside the list: no image
    assert all(syntax_check(c["expression"]) for c in rule["conditions"])


def test_a_symbol_without_ratio_stretches_and_drops_a_symbol_that_is_no_path():
    node = _node(
        '<widget type="symbol"><name>S</name><pv_name>Dev:State</pv_name><preserve_ratio>false</preserve_ratio>'
        + _symbols("a.png", "${F}")
        + "<array_index>2</array_index></widget>"
    )
    assert node["props"] == {"src": "a.png", "stretchMode": "stretch"}
    assert [c["value"] for c in node["rules"][0]["conditions"]] == ["a.png"]
    assert any("not a file path" in w for w in node["warnings"])
    assert any("array_index 2 not applied" in w for w in node["warnings"])


def test_a_text_symbol_clamps_its_index_and_shows_a_smiley_before_a_value():
    node = _node(
        '<widget type="text-symbol"><name>T</name><pv_name>Dev:Mode</pv_name>' + _symbols("A", "B", "C") + "</widget>"
    )
    assert node["type"] == "text-label"
    props = node["props"]
    assert props["text"] == "\u263a"
    assert "backgroundColor" not in props  # transparent by default
    assert props["foregroundColor"] == "#000000"
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "text"
    assert [(c["expression"], c["value"]) for c in rule["conditions"]] == [("{0} < 1", "A"), ("{0} < 2", "B")]
    assert rule["default"] == "C"
