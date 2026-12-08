"""Actions of widgets that are not buttons run on a click on the node."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_OPEN = (
    '<action type="open_display"><file>detail.bob</file><target>tab</target><description>Detail</description></action>'
)
_WRITE = '<action type="write_pv"><pv_name>Dev:Reset</pv_name><value>1</value><description>Reset</description></action>'


def _nodes(*widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>Click</name>' + "".join(widgets) + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def _widget(wtype: str, actions: str, extra: str = "") -> str:
    return f'<widget type="{wtype}"><name>W</name>{extra}<actions>{actions}</actions></widget>'


def test_a_rectangle_runs_its_one_action_on_a_click():
    (rect,) = _nodes(_widget("rectangle", _OPEN))
    assert rect["type"] == "rectangle"
    assert rect["props"]["actions"] == [
        {"type": "open_display", "file": "detail.screen.json", "target": "tab", "description": "Detail"}
    ]
    assert "actionsAsMenu" not in rect["props"] and "confirmWrites" not in rect["props"]
    assert any("actions run on a click" in w for w in rect["warnings"])


def test_two_actions_are_a_menu_and_a_write_asks_first():
    (readout,) = _nodes(_widget("textupdate", _OPEN + _WRITE, "<pv_name>Dev:Value</pv_name>"))
    assert [a["type"] for a in readout["props"]["actions"]] == ["open_display", "write_pv"]
    assert readout["props"]["actionsAsMenu"] is True
    assert readout["props"]["confirmWrites"] is True


def test_a_container_does_not_run_actions_on_a_click():
    (embed,) = _nodes(_widget("embedded", _OPEN, "<file>inner.bob</file>"))
    assert "actions" not in embed["props"]
    assert any("a click on this embedded widget would also run them" in w for w in embed["warnings"])


def test_a_group_does_not_run_actions_on_a_click():
    group = _widget("group", _OPEN, '<widget type="label"><name>L</name><text>t</text></widget>')
    (node,) = _nodes(group)
    assert "actions" not in node["props"]
    assert any("a click on this group widget would also run them" in w for w in node["warnings"])


def test_a_writer_keeps_its_own_click():
    (combo,) = _nodes(_widget("combo", _OPEN, "<pv_name>Dev:Mode</pv_name>"))
    assert "actions" not in combo["props"]
