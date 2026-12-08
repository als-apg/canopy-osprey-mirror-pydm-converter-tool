"""Phoebus text fonts: the family, bold and italic of a label, text update, text entry and button."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _nodes(widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>S</name>' + widgets + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def _font(style: str) -> str:
    return f'<font><font family="Liberation Sans" style="{style}" size="14.0"/></font>'


def test_a_bold_italic_label_keeps_its_family_weight_and_posture():
    (label,) = _nodes(f'<widget type="label"><name>T</name><text>Title</text>{_font("BOLD_ITALIC")}</widget>')
    props = label["props"]
    assert label["type"] == "text-label"
    assert (props["fontFamily"], props["fontSize"], props["fontBold"], props["fontItalic"]) == (
        "Liberation Sans",
        14,
        True,
        True,
    )


def test_a_regular_text_update_has_a_family_and_no_weight_or_posture():
    (readout,) = _nodes(
        f'<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name>{_font("REGULAR")}</widget>'
    )
    props = readout["props"]
    assert readout["type"] == "pv-label"
    assert props["fontFamily"] == "Liberation Sans"
    assert "fontBold" not in props and "fontItalic" not in props


def test_a_bold_text_entry_and_a_bold_button_keep_their_weight():
    entry, button = _nodes(
        '<widget type="textentry"><name>E</name><pv_name>DEV:PV2</pv_name>'
        f"{_font('BOLD')}</widget>"
        '<widget type="action_button"><name>B</name><text>Go</text>'
        f"{_font('BOLD')}</widget>"
    )
    assert entry["type"] == "pv-text-input" and entry["props"]["fontBold"] is True
    assert button["type"] == "regular-button" and button["props"]["fontBold"] is True
    assert button["props"]["fontFamily"] == "Liberation Sans"


def test_a_led_font_keeps_no_family_key():
    (led,) = _nodes(f'<widget type="led"><name>L</name><pv_name>DEV:PV3</pv_name>{_font("BOLD")}</widget>')
    assert led["type"] == "pv-led"
    assert "fontFamily" not in led["props"] and "fontBold" not in led["props"]


def test_a_text_widget_without_a_font_prop_draws_in_phoebus_default_font():
    label, readout, button = _nodes(
        '<widget type="label"><name>T</name><text>Title</text></widget>'
        '<widget type="textupdate"><name>R</name><pv_name>DEV:PV1</pv_name></widget>'
        '<widget type="action_button"><name>B</name><text>Go</text></widget>'
    )
    for node in (label, readout, button):
        props = node["props"]
        assert (props["fontFamily"], props["fontSize"]) == ("Liberation Sans", 14)
        assert "fontBold" not in props and "fontItalic" not in props


def test_a_font_with_a_family_but_no_size_draws_at_the_default_size():
    (label,) = _nodes(
        '<widget type="label"><name>T</name><text>Title</text>'
        '<font><font family="helvetica" style="BOLD"/></font></widget>'
    )
    assert (label["props"]["fontFamily"], label["props"]["fontSize"]) == ("helvetica", 14)
    assert label["props"]["fontBold"] is True
