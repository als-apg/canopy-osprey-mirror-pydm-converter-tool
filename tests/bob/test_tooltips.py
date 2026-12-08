"""An authored ``tooltip`` -> the node's ``hoverLabel``, shown on every hover."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_OPEN = (
    '<actions><action type="open_display"><file>detail.bob</file><target>tab</target>'
    "<description>Detail</description></action></actions>"
)


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>Tips</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def _button(tooltip: str, actions: str = _OPEN) -> dict:
    return _node(
        f'<widget type="action_button"><name>B</name><pv_name>Dev:State</pv_name>'
        f"<tooltip>{tooltip}</tooltip>{actions}</widget>"
    )


def test_an_authored_tooltip_becomes_the_hover_label():
    props = _button("Open the $(SYS) detail for $(pv_name)")["props"]
    assert props["hoverLabel"] == "Open the ${SYS} detail for Dev:State"
    assert props["hoverLabelAlways"] is True


@pytest.mark.parametrize("tooltip", ["$(actions)", "$(pv_name)", "$(pv_name)\n$(pv_value)", "  ", "Now: $(pv_value)"])
def test_default_and_live_value_tooltips_are_left_out(tooltip):
    props = _button(tooltip)["props"]
    assert "hoverLabel" not in props
    assert "hoverLabelAlways" not in props


def test_a_node_without_actions_gets_its_hover_label_too():
    assert _button("Open it", actions="")["props"]["hoverLabel"] == "Open it"
    readout = _node(
        '<widget type="textupdate"><name>T</name><pv_name>Dev:V</pv_name><tooltip>Beam current</tooltip></widget>'
    )
    assert readout["props"]["hoverLabel"] == "Beam current"


def test_a_shape_with_actions_shows_its_tooltip():
    rect = _node(f'<widget type="rectangle"><name>R</name><tooltip>Go to detail</tooltip>{_OPEN}</widget>')
    assert rect["props"]["hoverLabel"] == "Go to detail"
