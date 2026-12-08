"""Macros handed to an opened or embedded display: a value that names a display, or that
the node's own file uses, passes the same scheme/host gate as the file."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(*widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>D</name>' + "".join(widgets) + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def _macros(values: dict[str, str]) -> str:
    return "<macros>" + "".join(f"<{k}>{v}</{k}>" for k, v in values.items()) + "</macros>"


def _embedded(file: str, macros: dict[str, str]) -> dict:
    (node,) = _nodes(
        f'<widget type="embedded" version="2.0.0"><name>E</name><file>{file}</file>{_macros(macros)}</widget>'
    )
    return node


@pytest.mark.parametrize(
    ("file", "macros"),
    [
        ("$(F)", {"F": "https://evil.example/x.bob"}),
        ("$(F)", {"F": "//evil.example/x"}),
        ("$(D)/x.bob", {"D": "/"}),
        ("$(D)x.bob", {"D": "https://evil.example/"}),
    ],
)
def test_an_embedded_display_whose_file_its_macros_turn_into_a_host_has_no_file(file, macros):
    node = _embedded(file, macros)
    assert "file" not in node["props"]
    assert any("not a file path" in w for w in node["warnings"])
    assert "evil" not in str(node["props"].get("macros", {}))


def test_a_macro_that_names_a_display_names_the_converted_screen():
    # The widget's own macros apply to its file (Phoebus), so the file is substituted.
    node = _embedded("$(F)", {"F": "sub/panel.bob", "DEV": "SR01"})
    assert node["props"]["file"] == "sub/panel.screen.json"
    assert node["props"]["macros"] == {"F": "sub/panel.screen.json", "DEV": "SR01"}


def test_a_macro_the_file_uses_as_a_directory_is_substituted():
    node = _embedded("$(D)panel.bob", {"D": "ops/"})
    assert node["props"]["file"] == "ops/panel.screen.json"
    assert node["props"]["macros"] == {"D": "ops/"}


def test_a_runtime_macro_the_file_uses_as_a_directory_is_kept_as_written():
    node = _embedded("$(D)panel.bob", {"P": "SR01"})
    assert node["props"]["file"] == "${D}panel.screen.json"
    assert node["props"]["macros"] == {"P": "SR01"}


def test_a_display_macro_the_file_does_not_use_is_dropped_alone():
    node = _embedded("panel.bob", {"P": "https://evil.example/x.bob", "DEV": "SR01"})
    assert node["props"]["file"] == "panel.screen.json"
    assert node["props"]["macros"] == {"DEV": "SR01"}
    assert any("macro P" in w for w in node["warnings"])


def test_an_open_display_whose_macro_names_a_host_is_dropped():
    (button,) = _nodes(
        '<widget type="action_button" version="3.0.0"><name>B</name><actions>'
        '<action type="open_display"><file>$(F)</file>'
        + _macros({"F": "https://evil.example/x.bob"})
        + "</action></actions></widget>"
    )
    assert not button["props"].get("actions")
    assert any("not a file path" in w for w in button["warnings"])


def test_a_template_instance_whose_macro_names_a_host_is_not_shown():
    (node,) = _nodes(
        '<widget type="template"><name>T</name><file>$(F)</file><instances>'
        "<instance>" + _macros({"F": "https://evil.example/x.bob"}) + "</instance>"
        "<instance>" + _macros({"F": "row.bob"}) + "</instance></instances></widget>"
    )
    assert [child["props"]["macros"]["F"] for child in node["children"]] == ["row.screen.json"]
    assert any("not a file path" in w for w in node["warnings"])


def test_a_navigation_tab_whose_macro_names_a_host_shows_nothing():
    (tabs,) = _nodes(
        '<widget type="navtabs"><name>N</name><tabs>'
        "<tab><name>A</name><file>$(F)</file>" + _macros({"F": "https://evil.example/x.bob"}) + "</tab>"
        "<tab><name>B</name><file>$(F)</file>" + _macros({"F": "b.bob"}) + "</tab></tabs></widget>"
    )
    first, second = tabs["children"]
    assert first["type"] == "group" and "file" not in first["props"]
    assert (second["props"]["file"], second["props"]["macros"]["F"]) == ("${F}", "b.screen.json")


def test_a_refused_template_instance_keeps_its_place():
    (node,) = _nodes(
        '<widget type="template"><name>T</name><width>100</width><height>100</height><file>$(F)</file>'
        "<instances><instance>" + _macros({"F": "//evil.example/x"}) + "</instance>"
        "<instance>" + _macros({"F": "row.bob"}) + "</instance></instances></widget>"
    )
    (row,) = node["children"]
    assert row["geometry"]["y"] > 0
