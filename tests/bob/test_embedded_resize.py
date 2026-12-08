"""Phoebus embedded ``resize`` -> the embedded-display ``resize`` the runtime draws."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _embed(resize: str | None) -> dict:
    element = "" if resize is None else f"<resize>{resize}</resize>"
    data = (
        '<display version="2.0.0"><name>D</name><widget type="embedded" version="2.0.0"><name>E</name>'
        f"<file>panel.bob</file><width>100</width><height>50</height>{element}</widget></display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    assert node["type"] == "embedded-display"
    return node


@pytest.mark.parametrize(
    "resize, mode",
    [
        ("0", "scroll"),
        ("1", "fit"),
        ("2", "size-to-content"),
        ("3", "stretch"),
        ("4", "crop"),
        ("SizeToContent", "size-to-content"),
        ("StretchContent", "stretch"),
    ],
)
def test_each_resize_mode_is_carried(resize, mode):
    assert _embed(resize)["props"]["resize"] == mode


def test_without_resize_the_content_keeps_its_size_with_scroll_bars():
    assert _embed(None)["props"]["resize"] == "scroll"


def test_an_unknown_resize_warns_and_scrolls():
    node = _embed("9")
    assert node["props"]["resize"] == "scroll"
    assert any("resize '9' not understood" in w for w in node["warnings"])


def _embedded_file(file: str) -> dict:
    data = (
        '<display version="2.0.0"><name>D</name><widget type="embedded" version="2.0.0"><name>E</name>'
        f"<file>{file}</file></widget></display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def test_a_default_in_the_file_macro_names_the_converted_screen():
    assert _embedded_file("$(F=sub/panel.bob)")["props"]["file"] == "${F=sub/panel.screen.json}"


@pytest.mark.parametrize(
    "file",
    [
        "$(F=https://evil.example/x.bob)",
        "$(D) //evil/x.bob",
        "$(F= //evil.example/x.bob)",
        "$(F=\\\\evil.example\\x.bob)",
        "\\\\evil.example\\x.bob",
    ],
)
def test_a_file_a_macro_default_or_a_space_turns_into_a_host_is_refused(file):
    node = _embedded_file(file)
    assert "file" not in node["props"]
    assert any("evil" in w for w in node["warnings"])


def test_a_file_an_empty_macro_turns_into_a_host_is_left_to_the_viewer():
    # The viewer checks the expanded name when it embeds the screen.
    assert _embedded_file("$(D)//x.bob")["props"]["file"] == "${D}//x.screen.json"


def test_a_group_name_warns_that_the_whole_display_is_shown():
    data = (
        b'<display version="2.0.0"><name>D</name><widget type="embedded" version="2.0.0"><name>E</name>'
        b"<file>panel.bob</file><group_name>G1</group_name></widget></display>"
    )
    (node,) = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"]
    assert node["props"]["file"] == "panel.screen.json"
    assert "E: shows all of panel.bob; Phoebus shows only the widgets in its group G1" in node["warnings"]
