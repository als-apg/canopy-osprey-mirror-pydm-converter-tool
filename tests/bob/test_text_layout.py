"""Phoebus label and text update: wrap_words (on unless false) and rotation_step."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>S</name>' + widgets + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def test_a_label_wraps_its_words_unless_wrap_words_is_false():
    wrapping, single = _nodes(
        '<widget type="label"><name>A</name><text>Auto-trigger thresholds</text></widget>'
        '<widget type="label"><name>B</name><text>Arm</text>'
        "<wrap_words>false</wrap_words></widget>"
    )
    assert wrapping["props"]["wrapWords"] is True
    assert single["props"]["wrapWords"] is False


def test_a_text_update_wraps_its_words_by_default():
    (readout,) = _nodes('<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name></widget>')
    assert readout["type"] == "pv-label"
    assert readout["props"]["wrapWords"] is True


def test_a_label_turns_by_its_rotation_step_stated_clockwise():
    quarter, half, three_quarter, upright = _nodes(
        '<widget type="label"><name>Q</name><text>CONTROL LOGIC</text><rotation_step>1</rotation_step></widget>'
        '<widget type="label"><name>H</name><text>CONTROL LOGIC</text><rotation_step>2</rotation_step></widget>'
        '<widget type="label"><name>T</name><text>CONTROL LOGIC</text><rotation_step>3</rotation_step></widget>'
        '<widget type="label"><name>U</name><text>CONTROL LOGIC</text><rotation_step>0</rotation_step></widget>'
    )
    # NINETY is a quarter turn counter-clockwise: 270 degrees clockwise.
    assert quarter["props"]["rotation"] == 270
    assert half["props"]["rotation"] == 180
    assert three_quarter["props"]["rotation"] == 90
    assert "rotation" not in upright["props"]


def test_a_text_update_keeps_no_rotation():
    (readout,) = _nodes(
        '<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name><rotation_step>1</rotation_step></widget>'
    )
    assert "rotation" not in readout["props"]


def test_a_button_has_no_wrap_or_rotation_key():
    (button,) = _nodes('<widget type="action_button"><name>B</name><text>Go</text></widget>')
    assert "wrapWords" not in button["props"] and "rotation" not in button["props"]


def test_a_label_and_a_text_update_sit_at_the_top_unless_their_vertical_alignment_says_otherwise():
    top, middle, readout = _nodes(
        '<widget type="label"><name>A</name><text>Arm</text></widget>'
        '<widget type="label"><name>B</name><text>Arm</text><vertical_alignment>1</vertical_alignment></widget>'
        '<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name>'
        "<vertical_alignment>2</vertical_alignment></widget>"
    )
    assert (top["props"]["valign"], middle["props"]["valign"], readout["props"]["valign"]) == (
        "top",
        "middle",
        "bottom",
    )


def test_a_button_states_no_vertical_alignment():
    (button,) = _nodes('<widget type="action_button"><name>B</name><text>Go</text></widget>')
    assert "valign" not in button["props"]


def test_a_text_entry_places_its_value_by_its_alignments():
    centred, right, top, plain = _nodes(
        '<widget type="textentry"><name>A</name><pv_name>DEV:SP</pv_name>'
        "<horizontal_alignment>1</horizontal_alignment><vertical_alignment>1</vertical_alignment></widget>"
        '<widget type="textentry"><name>B</name><pv_name>DEV:SP</pv_name>'
        "<horizontal_alignment>2</horizontal_alignment></widget>"
        '<widget type="textentry"><name>C</name><pv_name>DEV:SP</pv_name>'
        "<vertical_alignment>0</vertical_alignment></widget>"
        '<widget type="textentry"><name>D</name><pv_name>DEV:SP</pv_name></widget>'
    )
    assert (centred["props"]["align"], centred["props"]["valign"]) == ("center", "middle")
    # TextEntryWidget's vertical alignment is MIDDLE unless the file says otherwise.
    assert right["props"]["align"] == "right" and "valign" not in right["props"]
    assert (top["props"]["align"], top["props"]["valign"]) == ("left", "top")
    assert "align" not in plain["props"] and "valign" not in plain["props"]
