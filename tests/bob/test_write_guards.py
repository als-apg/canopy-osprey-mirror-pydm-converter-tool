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
