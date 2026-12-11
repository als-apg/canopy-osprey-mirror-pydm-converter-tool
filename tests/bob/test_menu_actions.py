"""Actions of widgets that are not action buttons are rows of the node's right-click menu.

Phoebus lists a widget's actions in its context menu, and a click on a widget that is not
a button runs none of them; the node carries them with ``actionsOn: "menu"``.
"""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_OPEN = (
    '<action type="open_display"><file>detail.bob</file><target>tab</target><description>Detail</description></action>'
)
_WRITE = '<action type="write_pv"><pv_name>Dev:Reset</pv_name><value>1</value><description>Reset</description></action>'
_OPEN_IR = {"type": "open_display", "file": "detail.screen.json", "target": "tab", "description": "Detail"}
_WRITE_IR = {"type": "write_pv", "pvName": "Dev:Reset", "value": "1", "description": "Reset"}


def _nodes(*widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>Menu</name>' + "".join(widgets) + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def _widget(wtype: str, actions: str, extra: str = "") -> str:
    return f'<widget type="{wtype}"><name>W</name>{extra}<actions>{actions}</actions></widget>'


def _assert_menu(node: dict, actions: list[dict]) -> None:
    assert node["props"]["actions"] == actions
    assert node["props"]["actionsOn"] == "menu"
    assert "actionsAsMenu" not in node["props"] and "confirmWrites" not in node["props"]
    assert not any("action" in w for w in node.get("warnings", []))


def test_a_readout_offers_its_action_in_the_menu():
    (readout,) = _nodes(_widget("textupdate", _OPEN, "<pv_name>Dev:Value</pv_name>"))
    _assert_menu(readout, [_OPEN_IR])


def test_two_actions_and_a_write_are_menu_rows_without_a_dialog():
    (rect,) = _nodes(_widget("rectangle", _OPEN + _WRITE))
    _assert_menu(rect, [_OPEN_IR, _WRITE_IR])


@pytest.mark.parametrize(
    ("wtype", "extra"),
    [
        ("slide_button", "<pv_name>Dev:On</pv_name>"),
        ("combo", "<pv_name>Dev:Mode</pv_name>"),
        ("embedded", "<file>inner.bob</file>"),
    ],
)
def test_writers_and_containers_keep_their_actions_in_the_menu(wtype, extra):
    (node,) = _nodes(_widget(wtype, _OPEN, extra))
    _assert_menu(node, [_OPEN_IR])


def test_a_group_keeps_its_actions_in_the_menu():
    (group,) = _nodes(_widget("group", _OPEN, '<widget type="label"><name>L</name><text>t</text></widget>'))
    assert group["type"] in ("group", "group-box")
    _assert_menu(group, [_OPEN_IR])
    (child,) = group["children"]
    assert "actions" not in child["props"]


def test_a_source_confirmation_still_asks_before_a_menu_write():
    (rect,) = _nodes(_widget("rectangle", _WRITE, "<show_confirm_dialog>true</show_confirm_dialog>"))
    assert rect["props"]["actionsOn"] == "menu"
    assert rect["props"]["confirmWrites"] is True


def test_an_action_button_still_runs_its_actions_on_a_click():
    (button,) = _nodes(_widget("action_button", _OPEN))
    assert button["props"]["actions"] == [_OPEN_IR]
    assert "actionsOn" not in button["props"]
