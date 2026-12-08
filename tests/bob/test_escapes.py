r"""An escaped macro reference (``\$(M)``, ``\${M}``) is text in Phoebus: the conversion
writes it as Phoebus wrote it, which the runtime shows as ``$(M)`` without reading M.
A bare ``$(M)`` would be a live reference in the IR."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

ESCAPED = (r"\$(M)", r"\${M}")


def _wire(widgets: str, macros: str = "") -> dict:
    data = f'<display version="2.0.0"><name>d</name>{macros}{widgets}</display>'.encode()
    return to_wire_dict(convert_bytes(data, kind="bob"))


def _only(widgets: str, macros: str = "") -> tuple[dict, dict]:
    wire = _wire(widgets, macros)
    return wire, wire["root"]["children"][0]


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_a_text_is_written_as_phoebus_wrote_it(ref):
    wire, node = _only(f'<widget type="label" version="2.0.0"><name>L</name><text>a {ref} b</text></widget>')
    assert node["props"]["text"] == f"a {ref} b"
    assert wire.get("macros", []) == []


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_beside_a_live_one_stays_escaped(ref):
    _, node = _only(
        f'<widget type="label" version="2.0.0"><name>L</name><text>$(M) {ref}</text></widget>',
        "<macros><M>m</M></macros>",
    )
    assert node["props"]["text"] == f"m {ref}"


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_a_pv_name_is_written_as_phoebus_wrote_it(ref):
    _, node = _only(f'<widget type="textupdate" version="2.0.0"><name>U</name><pv_name>pv:{ref}</pv_name></widget>')
    assert node["props"]["pv"] == f"pv:{ref}"


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_a_tooltip_is_written_as_phoebus_wrote_it(ref):
    _, node = _only(f'<widget type="label" version="2.0.0"><name>L</name><tooltip>t {ref}</tooltip></widget>')
    assert node["props"]["hoverLabel"] == f"t {ref}"


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_an_action_is_written_as_phoebus_wrote_it(ref):
    _, node = _only(
        '<widget type="action_button" version="3.0.0"><name>B</name><text>B</text><actions>'
        f'<action type="open_display"><file>panel.bob</file><target>tab</target><description>d {ref}</description>'
        f"<macros><X>x {ref}</X></macros></action></actions></widget>"
    )
    [action] = node["props"]["actions"]
    assert action["description"] == f"d {ref}"
    assert action["macros"] == {"X": f"x {ref}"}


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_an_embed_macro_list_is_written_as_phoebus_wrote_it(ref):
    _, node = _only(
        '<widget type="embedded" version="2.0.0"><name>E</name><file>panel.bob</file>'
        f"<macros><X>x {ref}</X></macros></widget>"
    )
    assert node["props"]["macros"] == {"X": f"x {ref}"}


@pytest.mark.parametrize("ref", ESCAPED)
def test_an_escaped_reference_in_a_rule_value_is_written_as_phoebus_wrote_it(ref):
    _, node = _only(
        '<widget type="label" version="2.0.0"><name>L</name><text>t</text><rules>'
        '<rule name="r" prop_id="text" out_exp="false"><exp bool_exp="pv0 &gt; 1">'
        f"<value>v {ref}</value></exp><pv_name>p</pv_name></rule></rules></widget>"
    )
    [rule] = node["rules"]
    assert [condition["value"] for condition in rule["conditions"]] == [f"v {ref}"]


@pytest.mark.parametrize("ref", ESCAPED)
def test_a_display_macro_default_keeps_an_escaped_reference(ref):
    wire, _ = _only(
        '<widget type="label" version="2.0.0"><name>L</name><text>$(N)</text></widget>',
        f"<macros><N>n {ref}</N></macros>",
    )
    assert wire["root"]["children"][0]["props"]["text"] == f"n {ref}"
