"""``border_alarm_sensitive`` (on unless set false) -> the node's ``alarmBorder``."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(*widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>Alarm</name>' + "".join(widgets) + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def test_readouts_entries_and_meters_ask_for_the_border_by_default():
    nodes = _nodes(
        *(
            f'<widget type="{t}"><name>{t}</name><pv_name>Dev:V</pv_name></widget>'
            for t in ("textupdate", "textentry", "meter")
        )
    )
    assert [(n["type"], n["props"]["alarmBorder"]) for n in nodes] == [
        ("pv-label", True),
        ("pv-text-input", True),
        ("pv-meter", True),
    ]


def test_an_explicit_false_turns_the_border_off():
    (readout,) = _nodes(
        '<widget type="textupdate"><name>T</name><pv_name>Dev:V</pv_name>'
        "<border_alarm_sensitive>false</border_alarm_sensitive></widget>"
    )
    assert readout["props"]["alarmBorder"] is False


def test_leds_combos_and_bool_buttons_ask_for_the_border_by_default():
    nodes = _nodes(
        *(
            f'<widget type="{t}"><name>{t}</name><pv_name>Dev:V</pv_name></widget>'
            for t in ("led", "combo", "bool_button")
        )
    )
    assert [(n["type"], n["props"]["alarmBorder"]) for n in nodes] == [
        ("pv-led", True),
        ("pv-enum-combobox", True),
        ("pv-button", True),
    ]


def test_choices_checkboxes_sliders_progress_bars_and_byte_monitors_ask_for_the_border_by_default():
    nodes = _nodes(
        *(
            f'<widget type="{t}"><name>{t}</name><pv_name>Dev:V</pv_name></widget>'
            for t in ("choice", "checkbox", "scaledslider", "progressbar", "byte_monitor")
        )
    )
    assert [(n["type"], n["props"]["alarmBorder"]) for n in nodes] == [
        ("pv-radio-group", True),
        ("pv-checkbox", True),
        ("pv-slider", True),
        ("pv-progress-bar", True),
        ("pv-byte-led", True),
    ]


def test_types_without_a_runtime_border_and_widgets_without_a_pv_ask_for_nothing():
    # A radio is a plain JFXBaseRepresentation in Phoebus: no alarm border.
    radio, bare = _nodes(
        '<widget type="radio"><name>R</name><pv_name>Dev:V</pv_name></widget>',
        '<widget type="textupdate"><name>T</name></widget>',
    )
    assert "alarmBorder" not in radio["props"] and "alarmBorder" not in bare["props"]


def test_a_rule_on_the_border_of_a_readout_is_lowered():
    (readout,) = _nodes(
        '<widget type="textupdate"><name>T</name><pv_name>Dev:V</pv_name>'
        '<rules><rule name="r" prop_id="border_alarm_sensitive" out_exp="false">'
        '<exp bool_exp="pv0 == 1"><value>false</value></exp><pv_name>Dev:Quiet</pv_name></rule></rules></widget>'
    )
    (rule,) = readout["rules"]
    assert rule["targetProperty"] == "alarmBorder"
    assert rule["default"] is True
