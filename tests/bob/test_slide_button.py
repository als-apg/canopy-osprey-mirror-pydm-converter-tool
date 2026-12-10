"""Phoebus ``slide_button`` -> ``pv-toggle`` with its label, colours, bit and confirmation."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def test_a_slide_button_keeps_its_label_colours_bit_and_confirmation():
    node = _node(
        '<widget type="slide_button"><name>S</name><pv_name>Dev:Ctl</pv_name><label>Pump</label><bit>3</bit>'
        '<on_color><color red="0" green="0" blue="255"/></on_color><confirm_dialog>BOTH</confirm_dialog>'
        "<confirm_message>Sure?</confirm_message><enabled>false</enabled></widget>"
    )
    assert node["type"] == "pv-toggle"
    props = node["props"]
    assert (props["pv"], props["label"], props["bit"], props["onColor"]) == ("Dev:Ctl", "Pump", 3, "#0000ff")
    assert (props["onLabel"], props["offLabel"]) == ("", "")
    assert (props["confirmWrites"], props["confirmText"], props["enabled"]) == (True, "Sure?", False)


def test_a_bare_slide_button_takes_the_phoebus_defaults():
    props = _node('<widget type="slide_button"><name>S</name><pv_name>Dev:Ctl</pv_name></widget>')["props"]
    assert (props["label"], props["foregroundColor"], props["onColor"], props["alarmBorder"]) == (
        "Label",
        "#000000",
        "#00ff00",
        True,
    )
    assert props["bit"] == 0 and "confirmWrites" not in props


def test_a_password_guarded_slide_button_stays_a_toggle_and_asks():
    node = _node('<widget type="slide_button"><name>S</name><pv_name>Dev:Ctl</pv_name><password>x</password></widget>')
    assert node["type"] == "pv-toggle"
    assert node["props"]["writePasswordHash"]["algorithm"] == "sha-256"
