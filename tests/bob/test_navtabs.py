"""Phoebus ``navtabs`` -> a ``tabs`` node whose pages embed each tab's display with its macros."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_NAVTABS = b"""<?xml version="1.0" encoding="UTF-8"?>
<display version="2.0.0">
  <name>Panel</name>
  <widget type="navtabs" version="2.0.0">
    <name>Stations</name>
    <macros><SYS>SYS1</SYS></macros>
    <tabs>
      <tab>
        <name>Status</name>
        <file>_status.bob</file>
        <macros><P>DEV1:</P></macros>
        <group_name></group_name>
      </tab>
      <tab>
        <name>Configuration</name>
        <file>_config.bob</file>
        <macros><P>DEV1:</P><CH>$(SYS):2</CH></macros>
        <group_name></group_name>
      </tab>
      <tab>
        <name>Waveforms</name>
        <file>sub/_waveforms.bob</file>
        <macros><P>DEV2:</P></macros>
        <group_name></group_name>
      </tab>
    </tabs>
    <x>20</x>
    <y>30</y>
    <width>800</width>
    <height>600</height>
    <direction>0</direction>
    <tab_width>200</tab_width>
    <tab_height>28</tab_height>
    <tab_spacing>4</tab_spacing>
  </widget>
</display>
"""


def _wire(data: bytes) -> dict:
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire


def _navtabs(data: bytes = _NAVTABS) -> dict:
    (node,) = _wire(data)["root"]["children"]
    return node


def test_navtabs_become_a_tab_container_whose_first_page_embeds_the_first_display():
    node = _navtabs()
    assert node["type"] == "tabs"
    assert node["props"]["tabs"] == ["Status", "Configuration", "Waveforms"]
    assert node["props"]["activeTab"] == 0
    assert "visible" not in node["props"]
    first = node["children"][0]
    assert first["type"] == "embedded-display"
    assert first["props"]["file"] == "_status.screen.json"
    assert first["props"]["resize"] == "scroll"
    assert "visible" not in first["props"]


def test_each_page_embeds_its_tab_display_with_the_widget_and_tab_macros():
    pages = _navtabs()["children"]
    assert [p["type"] for p in pages] == ["embedded-display"] * 3
    assert [(p["props"]["file"], p["props"]["macros"]) for p in pages] == [
        ("_status.screen.json", {"SYS": "SYS1", "P": "DEV1:"}),
        ("_config.screen.json", {"SYS": "SYS1", "P": "DEV1:", "CH": "SYS1:2"}),
        ("sub/_waveforms.screen.json", {"SYS": "SYS1", "P": "DEV2:"}),
    ]


def test_horizontal_tabs_keep_their_size_and_spacing_and_the_pages_sit_below_them():
    node = _navtabs()
    props = node["props"]
    assert (props["tabDirection"], props["tabWidth"], props["tabHeight"], props["tabSpacing"]) == (
        "horizontal",
        200,
        28,
        4,
    )
    # The body under the 28 px tab row, less its 1 px border and 4 px padding.
    assert {tuple(p["geometry"].values()) for p in node["children"]} == {(25, 63, 790, 562)}


def test_default_layout_is_a_column_of_100x30_tabs_with_the_pages_beside_it():
    data = (
        _NAVTABS.replace(b"<direction>0</direction>", b"")
        .replace(b"<tab_width>200</tab_width>", b"")
        .replace(b"<tab_height>28</tab_height>", b"")
        .replace(b"<tab_spacing>4</tab_spacing>", b"")
    )
    node = _navtabs(data)
    props = node["props"]
    assert (props["tabDirection"], props["tabWidth"], props["tabHeight"], props["tabSpacing"]) == (
        "vertical",
        100,
        30,
        2,
    )
    assert {tuple(p["geometry"].values()) for p in node["children"]} == {(125, 35, 690, 590)}


def test_the_selected_and_deselected_colours_are_carried_with_the_phoebus_defaults():
    props = _navtabs()["props"]
    assert (props["selectedColor"], props["deselectedColor"]) == ("#ececec", "#c8c8c8")
    data = _NAVTABS.replace(
        b"<tab_spacing>4</tab_spacing>",
        b'<tab_spacing>4</tab_spacing><selected_color><color red="255" green="0" blue="0"/></selected_color>',
    )
    assert _navtabs(data)["props"]["selectedColor"] == "#ff0000"


def test_active_tab_is_the_page_shown_first_clamped_to_the_tabs():
    data = _NAVTABS.replace(b"<tab_spacing>4</tab_spacing>", b"<tab_spacing>4</tab_spacing><active_tab>2</active_tab>")
    assert _navtabs(data)["props"]["activeTab"] == 2
    data = _NAVTABS.replace(b"<tab_spacing>4</tab_spacing>", b"<tab_spacing>4</tab_spacing><active_tab>9</active_tab>")
    assert _navtabs(data)["props"]["activeTab"] == 2


def test_a_tab_without_a_file_is_an_empty_page_with_a_warning():
    node = _navtabs(_NAVTABS.replace(b"<file>_config.bob</file>", b""))
    page = node["children"][1]
    assert page["type"] == "group"
    assert page.get("children", []) == []
    assert any("navigation tab 'Configuration' has no file" in w for w in node.get("warnings", []))


def test_a_tab_file_that_is_not_a_path_is_an_empty_page():
    data = (
        b'<display version="2.0.0"><name>D</name><widget type="navtabs" version="2.0.0"><name>Tabs</name>'
        b"<tabs><tab><name>Bad</name><file>javascript:alert(1)</file></tab>"
        b"<tab><name>Good</name><file>good.bob</file></tab></tabs></widget></display>"
    )
    node = _navtabs(data)
    bad, good = node["children"]
    assert bad["type"] == "group"
    assert good["props"]["file"] == "good.screen.json"
    assert "Tabs: navigation tab 'Bad' 'javascript:alert(1)' is not a file path; dropped" in node["warnings"]


def test_a_tab_file_that_starts_with_a_macro_is_embedded_with_the_macro():
    data = _NAVTABS.replace(b"<file>_config.bob</file>", b"<file>$(ROOT)/panel.bob</file>")
    status, config, _ = _navtabs(data)["children"]
    assert config["props"]["file"] == "${ROOT}/panel.screen.json"
    assert status["props"]["file"] == "_status.screen.json"


def test_tab_names_default_to_tab_n_and_an_empty_name_stays_empty():
    data = (
        b'<display version="2.0.0"><name>D</name><widget type="navtabs" version="2.0.0"><name>Tabs</name>'
        b"<tabs><tab><file>a.bob</file></tab><tab><name></name><file>b.bob</file></tab></tabs></widget></display>"
    )
    assert _navtabs(data)["props"]["tabs"] == ["Tab 1", ""]


def test_tab_macros_carry_the_group_scope():
    """Phoebus joins a tab's macros onto the widget's effective macros, group scope included."""
    bob = b"""<?xml version="1.0" encoding="UTF-8"?>
<display version="2.0.0"><name>D</name>
<widget type="group" version="2.0.0"><name>G</name><x>0</x><y>0</y><width>300</width><height>200</height>
  <macros><SYS>S1</SYS><P>GROUP</P></macros>
  <widget type="navtabs" version="2.0.0"><name>N</name><x>0</x><y>0</y><macros><W>w</W></macros>
    <tabs>
      <tab><name>A</name><file>a.bob</file><macros><P>$(SYS):A</P></macros></tab>
      <tab><name>B</name><file>b.bob</file></tab>
    </tabs>
  </widget>
</widget>
</display>"""
    group = _wire(bob)["root"]["children"][0]
    (navtabs,) = group["children"]
    a, b = navtabs["children"]
    assert a["props"]["macros"] == {"SYS": "S1", "P": "S1:A", "W": "w"}
    assert b["props"]["macros"] == {"SYS": "S1", "P": "GROUP", "W": "w"}
