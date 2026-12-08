"""A display macro whose value reads a name the caller hands (``Z=$(P)_z``) is expanded
by Phoebus against the caller's macros, before a widget's macro list sets that name.
The runtime reads a reference in a macro list from the list when the list sets the
name, so such a macro is declared on the screen instead of written into the list."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

_KINDS = {
    "embedded": '<widget type="embedded" version="2.0.0"><name>W</name><file>child.bob</file>{own}</widget>',
    "template": (
        '<widget type="template" version="2.0.0"><name>W</name><file>child.bob</file>'
        "<instances><instance>{own}</instance></instances></widget>"
    ),
    "navtabs": (
        '<widget type="navtabs" version="2.0.0"><name>W</name><tabs><tab><name>t</name>'
        "<file>child.bob</file>{own}<group_name></group_name></tab></tabs></widget>"
    ),
    "open_display": (
        '<widget type="action_button" version="3.0.0"><name>W</name><text>W</text><actions>'
        '<action type="open_display"><file>child.bob</file><target>tab</target><description>o</description>'
        "{own}</action></actions></widget>"
    ),
}


def _wire(kind: str, display_macros: str, own: str) -> dict:
    widget = _KINDS[kind].format(own=f"<macros>{own}</macros>")
    data = f'<display version="2.0.0"><name>d</name><macros>{display_macros}</macros>{widget}</display>'
    return to_wire_dict(convert_bytes(data.encode(), kind="bob"))


def _lists(node: dict) -> list[dict]:
    """Every macro list a node and its children hand on."""
    props = node.get("props", {})
    out = [props["macros"]] if isinstance(props.get("macros"), dict) else []
    out += [action["macros"] for action in props.get("actions") or [] if "macros" in action]
    for child in node.get("children") or []:
        out += _lists(child)
    return out


@pytest.mark.parametrize("kind", sorted(_KINDS))
def test_a_display_macro_reading_a_name_the_list_sets_is_declared_on_the_screen(kind):
    wire = _wire(kind, "<Z>$(P)_z</Z>", "<P>from_list</P>")
    assert [(m["name"], m.get("default")) for m in wire["macros"]] == [("Z", "${P}_z")]
    [handed] = _lists(wire["root"])
    assert handed == {"P": "from_list"}


@pytest.mark.parametrize("kind", sorted(_KINDS))
def test_a_display_macro_the_list_does_not_shadow_is_written_into_the_list(kind):
    wire = _wire(kind, "<Z>$(P)_z</Z>", "<Q>q</Q>")
    assert wire.get("macros", []) == []
    [handed] = _lists(wire["root"])
    assert handed == {"Z": "${P}_z", "Q": "q"}


@pytest.mark.parametrize("kind", sorted(_KINDS))
def test_a_resolved_display_macro_is_written_into_the_list(kind):
    wire = _wire(kind, "<P>p</P><Z>$(P)_z</Z>", "<P>from_list</P>")
    assert wire.get("macros", []) == []
    [handed] = _lists(wire["root"])
    assert handed == {"P": "from_list", "Z": "p_z"}
