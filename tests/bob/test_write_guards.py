"""Write guards of the Phoebus source: confirmation dialog, password, ``enabled`` and ``bit``."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _display(*widgets: str) -> bytes:
    return ('<display version="2.0.0"><name>Guards</name>' + "".join(widgets) + "</display>").encode()


def _nodes(*widgets: str) -> list[dict]:
    wire = to_wire_dict(convert_bytes(_display(*widgets), kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


_WRITE = (
    '<actions><action type="write_pv"><pv_name>Dev:Reset</pv_name><value>1</value>'
    "<description>Reset</description></action></actions>"
)


def _button(extra: str = "", actions: str = _WRITE) -> str:
    return f'<widget type="action_button" version="3.0.0"><name>Reset</name>{actions}{extra}</widget>'


def test_a_confirmed_action_button_asks_with_its_message():
    (button,) = _nodes(
        _button("<show_confirm_dialog>true</show_confirm_dialog><confirm_message>Reset $(DEV)?</confirm_message>")
    )
    assert button["props"]["confirmWrites"] is True
    assert button["props"]["confirmText"] == "Reset ${DEV}?"
    (node,) = convert_bytes(
        _display(_button("<show_confirm_dialog>true</show_confirm_dialog>")), kind="bob"
    ).root.children
    assert "show_confirm_dialog" not in node.dropped_props


def test_no_dialog_when_the_source_asks_for_none():
    plain, off = _nodes(_button(), _button("<show_confirm_dialog>false</show_confirm_dialog>"))
    assert "confirmWrites" not in plain["props"] and "confirmWrites" not in off["props"]


def test_a_bool_button_confirmed_on_one_edge_is_confirmed_on_every_write():
    both, push = _nodes(
        '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name>'
        "<show_confirm_dialog>1</show_confirm_dialog></widget>",
        '<widget type="bool_button"><name>P</name><pv_name>Dev:On</pv_name>'
        "<show_confirm_dialog>2</show_confirm_dialog></widget>",
    )
    assert both["props"]["confirmWrites"] is True and push["props"]["confirmWrites"] is True
    assert not any("confirmation" in w for w in both.get("warnings", []))
    assert any("Phoebus asks only on push" in w for w in push["warnings"])


def test_a_rule_on_the_dialog_leaves_it_always_on():
    (choice,) = _nodes(
        '<widget type="choice"><name>C</name><pv_name>Dev:Mode</pv_name>'
        '<rules><rule name="r" prop_id="show_confirm_dialog" out_exp="false">'
        '<exp bool_exp="pv0 == 1"><value>true</value></exp><pv_name>Dev:Expert</pv_name></rule></rules></widget>'
    )
    assert choice["props"]["confirmWrites"] is True
    assert any("always asked for" in w for w in choice["warnings"])


_OPEN = '<action type="open_display"><file>next.bob</file><target>tab</target><description>Next</description></action>'


def test_a_password_drops_the_write_actions_and_keeps_the_rest():
    (button,) = _nodes(_button("<password>1234</password>", actions=f"<actions>{_WRITE[9:-10]}{_OPEN}</actions>"))
    assert [a["type"] for a in button["props"]["actions"]] == ["open_display"]
    assert any("write actions dropped" in w and "a password" in w for w in button["warnings"])
    assert "1234" not in str(button)


def test_a_password_on_a_bool_button_makes_it_a_read_only_led():
    (led,) = _nodes(
        '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><password>x</password>'
        '<on_color><color red="0" green="255" blue="0"/></on_color></widget>'
    )
    assert led["type"] == "pv-led"
    assert led["props"]["pv"] == "Dev:On"
    assert led["props"]["onColor"] == "#00ff00"


def test_a_bool_button_on_one_bit_shows_that_bit_and_cannot_write():
    (bit,) = _nodes('<widget type="bool_button"><name>B</name><pv_name>Dev:Word</pv_name><bit>5</bit></widget>')
    assert bit["type"] == "pv-byte-led"
    assert (bit["props"]["pv"], bit["props"]["numBits"], bit["props"]["shift"]) == ("Dev:Word", 1, 5)
    assert any("shown read-only" in w and "bit 5" in w for w in bit["warnings"])


def test_an_led_on_one_bit_shows_that_bit():
    whole, one = _nodes(
        '<widget type="led"><name>L</name><pv_name>Dev:Word</pv_name><bit>-1</bit></widget>',
        '<widget type="led"><name>M</name><pv_name>Dev:Word</pv_name><bit>3</bit></widget>',
    )
    assert whole["type"] == "pv-led"
    assert one["type"] == "pv-byte-led"
    assert (one["props"]["numBits"], one["props"]["shift"]) == (1, 3)
    assert (one["props"]["onColor"], one["props"]["offColor"]) == ("#00ff00", "#3c643c")
    assert not one.get("warnings")


def test_an_enabled_writer_is_unchanged():
    (entry,) = _nodes(
        '<widget type="textentry"><name>E</name><pv_name>Dev:Set</pv_name><enabled>true</enabled></widget>'
    )
    assert entry["type"] == "pv-text-input"


def test_bit_0_on_a_bool_button_is_the_phoebus_default_and_still_writes():
    (button,) = _nodes('<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><bit>0</bit></widget>')
    assert button["type"] == "pv-button"
    assert button["props"]["pv"] == "Dev:On"


def test_bit_0_on_an_led_selects_bit_0():
    (led,) = _nodes('<widget type="led"><name>L</name><pv_name>Dev:Word</pv_name><bit>0</bit></widget>')
    assert led["type"] == "pv-byte-led"
    assert led["props"]["shift"] == 0


def test_a_disabled_action_button_keeps_its_actions_and_is_disabled():
    (button,) = _nodes(_button("<enabled>false</enabled>", actions=f"<actions>{_WRITE[9:-10]}{_OPEN}</actions>"))
    assert button["props"]["enabled"] is False
    assert [a["type"] for a in button["props"]["actions"]] == ["write_pv", "open_display"]


def test_a_disabled_text_entry_stays_an_entry_and_is_disabled():
    (entry,) = _nodes(
        '<widget type="textentry"><name>E</name><pv_name>Dev:Set</pv_name><enabled>false</enabled>'
        "<precision>2</precision></widget>"
    )
    assert entry["type"] == "pv-text-input"
    assert entry["props"]["enabled"] is False
    assert not any("read-only" in w for w in entry.get("warnings", []))


_ENABLED_RULE = (
    '<rules><rule name="lock" prop_id="enabled" out_exp="false"><exp bool_exp="pv0 == 1"><value>false</value>'
    "</exp><pv_name>Dev:Busy</pv_name></rule></rules>"
)


def test_a_rule_on_enabled_lowers_and_the_rule_alone_decides():
    choice, disabled = _nodes(
        f'<widget type="choice"><name>C</name><pv_name>Dev:Mode</pv_name>{_ENABLED_RULE}</widget>',
        f'<widget type="combo"><name>D</name><pv_name>Dev:Mode</pv_name><enabled>false</enabled>{_ENABLED_RULE}'
        "</widget>",
    )
    assert choice["type"] == "pv-radio-group"
    (rule,) = choice["rules"]
    assert (rule["targetProperty"], rule["default"]) == ("enabled", True)
    assert rule["conditions"] == [{"expression": "{0} == 1", "value": False}]
    assert "enabled" not in choice["props"]
    assert disabled["rules"][0]["default"] is False and "enabled" not in disabled["props"]
    assert not any("unsupported rule target" in w for w in choice.get("warnings", []))
